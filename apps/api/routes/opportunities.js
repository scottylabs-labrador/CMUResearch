import express from "express";
import { randomUUID } from "node:crypto";
import { getPool } from "../db/postgres.js";
import { requireAuth } from "../middleware/requireAuth.js";
import { requireOwner } from "../middleware/requireOwner.js";

const router = express.Router();

/** An error with an HTTP status, thrown by validation and caught by the routes. */
class HttpError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

const PAY_TYPES = ["paid", "unpaid", "credit", "unknown"];
const MAX_TITLE_LENGTH = 300;
const MAX_DESCRIPTION_LENGTH = 20000;
const MAX_TEXT_LENGTH = 500;
const MAX_LIST_ITEMS = 50;

/** Text columns, with their length limits. */
const TEXT_FIELDS = {
  description: MAX_DESCRIPTION_LENGTH,
  desired_skill_level: MAX_TEXT_LENGTH,
  position: MAX_TEXT_LENGTH,
  time_commitment: MAX_TEXT_LENGTH,
  anticipated_end_date: MAX_TEXT_LENGTH,
};

/** text[] columns. */
const LIST_FIELDS = ["prereqs", "relevant_links", "keywords"];

/**
 * The columns every listing response has. `colleges` and `departments` are
 * names from the junction tables, sorted. `contacts` are the owners, as
 * `{ id, name, email }`, in the order they were added. `source_key` and
 * `visibility` are internal and not returned.
 */
const OPPORTUNITY_FIELDS = `
  o.id, o.project_title, o.description, o.desired_skill_level, o.pay_type,
  o.position, o.prereqs, o.relevant_links, o.source, o.source_url,
  o.time_commitment, o.anticipated_end_date, o.keywords, o.created_at, o.updated_at,
  COALESCE(
    (SELECT json_agg(c.name ORDER BY c.name)
       FROM public.opportunity_colleges oc
       JOIN public.colleges c ON c.id = oc.college_id
      WHERE oc.opportunity_id = o.id),
    '[]'::json
  ) AS colleges,
  COALESCE(
    (SELECT json_agg(d.name ORDER BY d.name)
       FROM public.opportunity_departments od
       JOIN public.departments d ON d.id = od.department_id
      WHERE od.opportunity_id = o.id),
    '[]'::json
  ) AS departments,
  COALESCE(
    (SELECT json_agg(json_build_object('id', p.id, 'name', p.name, 'email', p.email)
                     ORDER BY ow.created_at, p.name)
       FROM public.opportunity_owners ow
       JOIN public.professors p ON p.id = ow.professor_id
      WHERE ow.opportunity_id = o.id),
    '[]'::json
  ) AS contacts`;

// ---------------------------------------------------------------------------
// Validation
// ---------------------------------------------------------------------------

/** A trimmed string of at most `max` characters, or a 400. */
function text(value, field, max) {
  if (typeof value !== "string") throw new HttpError(400, `${field} must be a string`);
  const trimmed = value.trim();
  if (trimmed.length > max) throw new HttpError(400, `${field} must be at most ${max} characters`);
  return trimmed;
}

/** A list of trimmed, non-empty, distinct strings, or a 400. */
function list(value, field) {
  if (!Array.isArray(value)) throw new HttpError(400, `${field} must be a list`);
  if (value.length > MAX_LIST_ITEMS) throw new HttpError(400, `${field} can have at most ${MAX_LIST_ITEMS} items`);
  const items = value.map((item) => text(item, field, MAX_TEXT_LENGTH)).filter(Boolean);
  return [...new Set(items)];
}

/**
 * The listing fields present in `body`, validated. With `partial` false,
 * `project_title` is required and missing fields take the column defaults.
 * `colleges` and `departments` stay names here; resolveCatalog() maps them.
 */
function parseOpportunity(body, { partial }) {
  if (body == null || typeof body !== "object" || Array.isArray(body)) {
    throw new HttpError(400, "Body must be a JSON object");
  }
  const values = {};

  if (body.project_title !== undefined || !partial) {
    values.project_title = text(body.project_title ?? "", "project_title", MAX_TITLE_LENGTH);
    if (!values.project_title) throw new HttpError(400, "project_title is required");
  }
  if (body.pay_type !== undefined) {
    if (!PAY_TYPES.includes(body.pay_type)) {
      throw new HttpError(400, `pay_type must be one of ${PAY_TYPES.join(", ")}`);
    }
    values.pay_type = body.pay_type;
  }
  for (const [field, max] of Object.entries(TEXT_FIELDS)) {
    if (body[field] !== undefined) values[field] = text(body[field], field, max);
  }
  for (const field of [...LIST_FIELDS, "colleges", "departments"]) {
    if (body[field] !== undefined) values[field] = list(body[field], field);
  }
  return values;
}

/** The contacts in a POST body as `{ name, email }`, distinct by email, or a 400. */
function parseContacts(value) {
  if (value === undefined) return [];
  if (!Array.isArray(value)) throw new HttpError(400, "contacts must be a list");
  if (value.length > MAX_LIST_ITEMS) throw new HttpError(400, `contacts can have at most ${MAX_LIST_ITEMS} items`);
  const byEmail = new Map();
  for (const contact of value) {
    if (contact == null || typeof contact !== "object") {
      throw new HttpError(400, "Each contact must be an object with a name and an email");
    }
    const name = text(contact.name ?? "", "contact name", MAX_TEXT_LENGTH);
    const email = text(contact.email ?? "", "contact email", 254);
    if (!name) throw new HttpError(400, "Each contact needs a name");
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) throw new HttpError(400, `Invalid contact email: ${email}`);
    byEmail.set(email.toLowerCase(), { name, email });
  }
  return [...byEmail.values()];
}

// ---------------------------------------------------------------------------
// Database helpers (each takes a client inside a transaction)
// ---------------------------------------------------------------------------

/** Runs `work(client)` in a transaction, rolling back if it throws. */
async function inTransaction(work) {
  const client = await getPool().connect();
  try {
    await client.query("BEGIN");
    const result = await work(client);
    await client.query("COMMIT");
    return result;
  } catch (err) {
    await client.query("ROLLBACK");
    throw err;
  } finally {
    client.release();
  }
}

/**
 * Maps college or department names to ids, matching case and surrounding
 * spaces loosely. Throws a 400 naming any that aren't in the catalog.
 * @param {"colleges" | "departments"} table
 */
async function resolveCatalog(client, table, names) {
  if (names.length === 0) return [];
  const keys = names.map((name) => name.toLowerCase());
  const { rows } = await client.query(
    `SELECT id, lower(btrim(name)) AS key FROM public.${table} WHERE lower(btrim(name)) = ANY($1)`,
    [keys]
  );
  const idByKey = new Map(rows.map((row) => [row.key, row.id]));
  const unknown = names.filter((name) => !idByKey.has(name.toLowerCase()));
  if (unknown.length > 0) throw new HttpError(400, `Unknown ${table}: ${unknown.join(", ")}`);
  return [...new Set(keys.map((key) => idByKey.get(key)))];
}

/** Replaces a listing's college or department links with `ids`. */
async function replaceLinks(client, table, column, opportunityId, ids) {
  await client.query(`DELETE FROM public.${table} WHERE opportunity_id = $1`, [opportunityId]);
  if (ids.length > 0) {
    await client.query(
      `INSERT INTO public.${table} (opportunity_id, ${column}) SELECT $1, unnest($2::text[])`,
      [opportunityId, ids]
    );
  }
}

/**
 * The id of the professor row with this email, creating one (source 'app')
 * if there is none. Rows linked to an account are preferred.
 */
async function findOrCreateProfessor(client, { name, email }) {
  const found = await client.query(
    `SELECT id FROM public.professors WHERE lower(email) = lower($1)
      ORDER BY user_id IS NOT NULL DESC, created_at LIMIT 1`,
    [email]
  );
  if (found.rows.length > 0) return found.rows[0].id;

  // The no-op update makes RETURNING give the existing row's id if a
  // concurrent request created it first.
  const { rows } = await client.query(
    `INSERT INTO public.professors (id, name, email, source, source_key)
     VALUES ($1, $2, $3, 'app', lower($3))
     ON CONFLICT (source, source_key) DO UPDATE SET name = public.professors.name
     RETURNING id`,
    [randomUUID(), name, email]
  );
  return rows[0].id;
}

/**
 * The id of the signed-in user's professor row: the one linked to their
 * account, else one with their email (which is then linked), else a new one.
 */
async function professorForUser(client, user) {
  const linked = await client.query(`SELECT id FROM public.professors WHERE user_id = $1`, [user.id]);
  if (linked.rows.length > 0) return linked.rows[0].id;

  const id = await findOrCreateProfessor(client, { name: user.name || user.email, email: user.email });
  await client.query(
    `UPDATE public.professors SET user_id = $2, updated_at = now() WHERE id = $1 AND user_id IS NULL`,
    [id, user.id]
  );
  return id;
}

async function fetchOpportunity(client, id) {
  const { rows } = await client.query(
    `SELECT ${OPPORTUNITY_FIELDS} FROM public.research_opportunities o WHERE o.id = $1`,
    [id]
  );
  return rows[0] ?? null;
}

/** Sends an HttpError's status, or logs and sends a 500. */
function sendError(res, err, message) {
  if (err instanceof HttpError) return res.status(err.status).json({ error: err.message });
  console.error(err);
  res.status(500).json({ error: message });
}

// ---------------------------------------------------------------------------
// GET /opportunities
// Returns every listing, newest first.
// ---------------------------------------------------------------------------
router.get("/", async (req, res) => {
  try {
    const { rows } = await getPool().query(
      `SELECT ${OPPORTUNITY_FIELDS} FROM public.research_opportunities o
        ORDER BY o.created_at DESC, o.id`
    );
    res.json(rows);
  } catch (err) {
    sendError(res, err, "Error fetching opportunities");
  }
});

// ---------------------------------------------------------------------------
// GET /opportunities/professor/:andrew_id
// Returns the listings one of whose owners has this Andrew ID: the part of
// their email before the @, or the Andrew ID of their linked account.
// ---------------------------------------------------------------------------
router.get("/professor/:andrew_id", async (req, res) => {
  try {
    const { rows } = await getPool().query(
      `SELECT ${OPPORTUNITY_FIELDS} FROM public.research_opportunities o
        WHERE EXISTS (
                SELECT 1
                  FROM public.opportunity_owners ow
                  JOIN public.professors p ON p.id = ow.professor_id
                  LEFT JOIN public."user" u ON u.id = p.user_id
                 WHERE ow.opportunity_id = o.id
                   AND (lower(split_part(p.email, '@', 1)) = lower($1) OR lower(u."andrewId") = lower($1))
              )
        ORDER BY o.created_at DESC, o.id`,
      [req.params.andrew_id.trim()]
    );
    res.json(rows);
  } catch (err) {
    sendError(res, err, "Error fetching opportunities");
  }
});

// ---------------------------------------------------------------------------
// GET /opportunities/:id
// Returns one listing, or 404.
// ---------------------------------------------------------------------------
router.get("/:id", async (req, res) => {
  try {
    const opportunity = await fetchOpportunity(getPool(), req.params.id);
    if (!opportunity) return res.status(404).json({ error: "Opportunity not found" });
    res.json(opportunity);
  } catch (err) {
    sendError(res, err, "Error fetching opportunity");
  }
});

// ---------------------------------------------------------------------------
// POST /opportunities
// Creates a listing. Only professors (faculty or staff) can post.
// Body: project_title (required), description, desired_skill_level,
// pay_type, position, time_commitment, anticipated_end_date, prereqs,
// relevant_links, keywords, colleges and departments (names from
// GET /catalog), and contacts ([{ name, email }]).
// The poster is always an owner. Each contact becomes an owner too, and gets
// a professor row (source 'app') if there's none with their email.
// Returns 201 with the listing; 400 for invalid fields or unknown names.
// ---------------------------------------------------------------------------
router.post("/", requireAuth, async (req, res) => {
  const user = req.session.user;
  if (!user.isProfessor) return res.status(403).json({ error: "Only professors can post opportunities" });

  try {
    const values = parseOpportunity(req.body, { partial: false });
    const contacts = parseContacts(req.body.contacts);

    const opportunity = await inTransaction(async (client) => {
      const collegeIds = await resolveCatalog(client, "colleges", values.colleges ?? []);
      const departmentIds = await resolveCatalog(client, "departments", values.departments ?? []);

      const id = randomUUID();
      await client.query(
        `INSERT INTO public.research_opportunities
           (id, project_title, description, desired_skill_level, pay_type, position,
            prereqs, relevant_links, time_commitment, anticipated_end_date, keywords, source)
         VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, 'app')`,
        [
          id,
          values.project_title,
          values.description ?? "",
          values.desired_skill_level || null,
          values.pay_type ?? "unknown",
          values.position || null,
          values.prereqs ?? [],
          values.relevant_links ?? [],
          values.time_commitment || null,
          values.anticipated_end_date || null,
          values.keywords ?? [],
        ]
      );
      await replaceLinks(client, "opportunity_colleges", "college_id", id, collegeIds);
      await replaceLinks(client, "opportunity_departments", "department_id", id, departmentIds);

      // Poster first, so they're listed first.
      const ownerIds = [await professorForUser(client, user)];
      for (const contact of contacts) {
        if (contact.email.toLowerCase() === (user.email ?? "").toLowerCase()) continue;
        ownerIds.push(await findOrCreateProfessor(client, contact));
      }
      for (const professorId of new Set(ownerIds)) {
        // clock_timestamp(), not now(): now() is the same for the whole transaction,
        // and created_at is what keeps the owners in the order they were added.
        await client.query(
          `INSERT INTO public.opportunity_owners (opportunity_id, professor_id, created_at)
           VALUES ($1, $2, clock_timestamp())
           ON CONFLICT DO NOTHING`,
          [id, professorId]
        );
      }
      return fetchOpportunity(client, id);
    });

    res.status(201).json(opportunity);
  } catch (err) {
    sendError(res, err, "Error adding research opportunity");
  }
});

// ---------------------------------------------------------------------------
// PATCH /opportunities/:id
// Updates the given fields of a listing. Owners only.
// Takes the same fields as POST except contacts, which can't be changed here.
// colleges and departments, when given, replace the existing links.
// Returns the updated listing.
// ---------------------------------------------------------------------------
router.patch("/:id", requireAuth, requireOwner, async (req, res) => {
  try {
    if (req.body?.contacts !== undefined) throw new HttpError(400, "contacts can't be changed");
    const { colleges, departments, ...columns } = parseOpportunity(req.body, { partial: true });
    if (Object.keys(columns).length === 0 && !colleges && !departments) {
      throw new HttpError(400, "No fields to update");
    }

    const opportunity = await inTransaction(async (client) => {
      const id = req.params.id;
      if (colleges) {
        await replaceLinks(client, "opportunity_colleges", "college_id", id, await resolveCatalog(client, "colleges", colleges));
      }
      if (departments) {
        await replaceLinks(client, "opportunity_departments", "department_id", id, await resolveCatalog(client, "departments", departments));
      }
      // Column names come from parseOpportunity's fixed lists, never from the body's keys.
      const entries = Object.entries(columns).map(([column, value]) =>
        [column, column in TEXT_FIELDS && column !== "description" ? value || null : value]
      );
      const assignments = entries.map(([column], i) => `${column} = $${i + 2}`);
      await client.query(
        `UPDATE public.research_opportunities SET ${[...assignments, "updated_at = now()"].join(", ")} WHERE id = $1`,
        [id, ...entries.map(([, value]) => value)]
      );
      return fetchOpportunity(client, id);
    });

    res.json(opportunity);
  } catch (err) {
    sendError(res, err, "Error updating research opportunity");
  }
});

// ---------------------------------------------------------------------------
// DELETE /opportunities/:id
// Deletes a listing and its links (saved bookmarks included). Owners only.
// Returns 204.
// ---------------------------------------------------------------------------
router.delete("/:id", requireAuth, requireOwner, async (req, res) => {
  try {
    await getPool().query(`DELETE FROM public.research_opportunities WHERE id = $1`, [req.params.id]);
    res.status(204).end();
  } catch (err) {
    sendError(res, err, "Error deleting research opportunity");
  }
});

export default router;
