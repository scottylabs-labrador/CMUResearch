import express from "express";
import { getPool } from "../db/postgres.js";

const router = express.Router();

/** How long the server and browsers reuse the catalog. It only changes with a migration. */
const CACHE_SECONDS = 60 * 60;

/** @type {{ promise: Promise<object>, loadedAt: number } | null} */
let cache = null;

async function loadCatalog() {
  const pool = getPool();
  const [colleges, departments] = await Promise.all([
    pool.query(`SELECT id, name FROM public.colleges ORDER BY name`),
    pool.query(
      `SELECT d.id, d.name,
              COALESCE(
                (SELECT json_agg(dc.college_id ORDER BY dc.college_id)
                   FROM public.department_colleges dc
                  WHERE dc.department_id = d.id),
                '[]'::json
              ) AS colleges
         FROM public.departments d
        ORDER BY d.name`
    ),
  ]);
  return { colleges: colleges.rows, departments: departments.rows };
}

// ---------------------------------------------------------------------------
// GET /catalog
// Returns every college and department, sorted by name:
//   { colleges: [{ id, name }], departments: [{ id, name, colleges: [collegeId] }] }
// The result is kept in memory for an hour (one query per server per hour at
// most) and browsers are told to cache it for the same time. After a migration
// changes the catalog, restart the API to serve the new names at once.
// ---------------------------------------------------------------------------
router.get("/", async (req, res) => {
  try {
    if (!cache || Date.now() - cache.loadedAt > CACHE_SECONDS * 1000) {
      // Store the promise, not the result, so requests that arrive while the
      // first query runs share it instead of each querying.
      const entry = { promise: loadCatalog(), loadedAt: Date.now() };
      cache = entry;
      entry.promise.catch(() => {
        if (cache === entry) cache = null;
      });
    }
    const catalog = await cache.promise;
    res.set("Cache-Control", `public, max-age=${CACHE_SECONDS}`);
    res.json(catalog);
  } catch (err) {
    console.error(err);
    res.status(500).json({ error: "Error fetching catalog" });
  }
});

export default router;
