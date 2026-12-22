import express from "express";
import { getPool } from "../db/postgres.js";

const router = express.Router();

/**
 * The columns every professor response has. `colleges` and `departments` are
 * the names from the junction tables, sorted, and `[]` when there are none.
 * `user_id`, `source` and `source_key` are internal and not returned.
 */
const PROFESSOR_FIELDS = `
  p.id, p.name, p.email, p.bio, p.media, p.positions, p.tags,
  COALESCE(
    (SELECT json_agg(c.name ORDER BY c.name)
       FROM public.professor_colleges pc
       JOIN public.colleges c ON c.id = pc.college_id
      WHERE pc.professor_id = p.id),
    '[]'::json
  ) AS colleges,
  COALESCE(
    (SELECT json_agg(d.name ORDER BY d.name)
       FROM public.professor_departments pd
       JOIN public.departments d ON d.id = pd.department_id
      WHERE pd.professor_id = p.id),
    '[]'::json
  ) AS departments`;

// ---------------------------------------------------------------------------
// GET /professors
// Returns every professor, sorted by name.
// ---------------------------------------------------------------------------
router.get("/", async (req, res) => {
  try {
    const { rows } = await getPool().query(
      `SELECT ${PROFESSOR_FIELDS} FROM public.professors p ORDER BY p.name, p.id`
    );
    res.json(rows);
  } catch (err) {
    console.error(err);
    res.status(500).json({ error: "Error fetching professors" });
  }
});

// ---------------------------------------------------------------------------
// GET /professors/:id
// Returns one professor, looked up by id, full email, or Andrew ID (the part
// of the email before the @, matched at any domain). Case is ignored for
// emails. When several match, an exact id wins, then an exact email, then an
// @andrew.cmu.edu address.
// ---------------------------------------------------------------------------
router.get("/:id", async (req, res) => {
  const raw = req.params.id.trim();
  if (!raw) return res.status(404).json({ error: "Professor not found" });
  const andrewId = raw.split("@")[0].trim();

  try {
    const { rows } = await getPool().query(
      `SELECT ${PROFESSOR_FIELDS}
         FROM public.professors p
        WHERE p.id = $1
           OR lower(p.email) = lower($1)
           OR (lower(split_part(p.email, '@', 1)) = lower($2) AND $2 <> '')
        ORDER BY p.id = $1 DESC,
                 lower(p.email) = lower($1) IS TRUE DESC,
                 lower(p.email) = lower($2) || '@andrew.cmu.edu' IS TRUE DESC,
                 p.id
        LIMIT 1`,
      [raw, andrewId]
    );
    if (rows.length === 0) return res.status(404).json({ error: "Professor not found" });
    res.json(rows[0]);
  } catch (err) {
    console.error(err);
    res.status(500).json({ error: "Error fetching professor" });
  }
});

export default router;
