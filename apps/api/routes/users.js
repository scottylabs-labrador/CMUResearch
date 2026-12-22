import express from "express";
import { getPool } from "../db/postgres.js";
import { requireAuth } from "../middleware/requireAuth.js";

const router = express.Router();

// All user routes require authentication.
router.use(requireAuth);

/**
 * Lets a request through only when :id is the signed-in user's own id.
 * Better Auth user ids are text, so they are compared as strings.
 * @type {import("express").RequestHandler}
 */
const requireSelf = (req, res, next) => {
  const session = /** @type {any} */ (req).session;
  if (session.user.id !== req.params.id) {
    return res.status(403).json({ error: "Forbidden" });
  }
  next();
};

/** Longest major a user can save. */
const MAX_MAJOR_LENGTH = 200;

/**
 * A user's profile, with `saved` as the ids of the listings they bookmarked
 * (oldest first). Resolves null when there is no such user.
 * The CMU directory fields (andrewId, names, class, affiliations, colleges,
 * departments) come from Keycloak on each sign-in and are read-only here.
 * @param {string} id
 */
async function fetchProfile(id) {
  const { rows } = await getPool().query(
    `SELECT u.id, u.name, u.email, u.image,
            u."andrewId", u."firstName", u."lastName", u."class", u.major,
            u.affiliations, u.colleges, u.departments,
            COALESCE(
              (SELECT json_agg(s.opportunity_id ORDER BY s.saved_at)
                 FROM public.saved_opportunities s
                WHERE s.user_id = u.id),
              '[]'::json
            ) AS saved
       FROM public."user" u
      WHERE u.id = $1`,
    [id]
  );
  return rows[0] ?? null;
}

/**
 * The ids of the listings a user saved, oldest first.
 * @param {string} userId
 * @returns {Promise<string[]>}
 */
async function fetchSaved(userId) {
  const { rows } = await getPool().query(
    `SELECT opportunity_id FROM public.saved_opportunities
      WHERE user_id = $1
      ORDER BY saved_at`,
    [userId]
  );
  return rows.map((row) => row.opportunity_id);
}

// ---------------------------------------------------------------------------
// GET /users/:id
// Returns the full profile for a user. Users may only fetch their own profile.
// ---------------------------------------------------------------------------
router.get("/:id", requireSelf, async (req, res) => {
  try {
    const user = await fetchProfile(req.params.id);
    if (!user) return res.status(404).json({ error: "User not found" });
    res.json(user);
  } catch (err) {
    console.error(err);
    res.status(500).json({ error: "Error fetching user" });
  }
});

// ---------------------------------------------------------------------------
// POST /users/saved/:id
// Adds or removes a single opportunity from the user's saved list.
// Body: { opportunityId: string, action: "add" | "remove" }
// Returns { saved: [opportunity ids] }. Saving a listing twice, or removing
// one that isn't saved, is not an error.
// ---------------------------------------------------------------------------
router.post("/saved/:id", requireSelf, async (req, res) => {
  const { opportunityId, action } = req.body ?? {};
  if (typeof opportunityId !== "string" || !opportunityId || !["add", "remove"].includes(action)) {
    return res.status(400).json({
      error: 'Body must include opportunityId and action ("add" or "remove")',
    });
  }

  try {
    if (action === "add") {
      await getPool().query(
        `INSERT INTO public.saved_opportunities (user_id, opportunity_id)
         VALUES ($1, $2)
         ON CONFLICT DO NOTHING`,
        [req.params.id, opportunityId]
      );
    } else {
      await getPool().query(
        `DELETE FROM public.saved_opportunities
          WHERE user_id = $1 AND opportunity_id = $2`,
        [req.params.id, opportunityId]
      );
    }
    res.json({ saved: await fetchSaved(req.params.id) });
  } catch (err) {
    // 23503: foreign key violation, so the listing (or user) doesn't exist.
    if (/** @type {any} */ (err).code === "23503") {
      return res.status(404).json({ error: "Opportunity not found" });
    }
    console.error(err);
    res.status(500).json({ error: "Error updating saved opportunities" });
  }
});

// ---------------------------------------------------------------------------
// POST /users/:id
// Updates the editable profile field: major.
// Read-only CMU fields (isProfessor, class, colleges, departments) are ignored.
// Returns the updated profile, in the same shape as GET /users/:id.
// ---------------------------------------------------------------------------
router.post("/:id", requireSelf, async (req, res) => {
  const { major } = req.body ?? {};
  if (major === undefined) {
    return res.status(400).json({ error: "No editable fields provided" });
  }
  if (typeof major !== "string" || major.length > MAX_MAJOR_LENGTH) {
    return res.status(400).json({ error: `major must be a string of at most ${MAX_MAJOR_LENGTH} characters` });
  }

  try {
    const { rowCount } = await getPool().query(
      `UPDATE public."user" SET major = $1, "updatedAt" = now() WHERE id = $2`,
      [major.trim(), req.params.id]
    );
    if (rowCount === 0) return res.status(404).json({ error: "User not found" });
    res.json(await fetchProfile(req.params.id));
  } catch (err) {
    console.error(err);
    res.status(500).json({ error: "Error updating user" });
  }
});

export default router;
