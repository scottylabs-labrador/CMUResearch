import { getPool } from "../db/postgres.js";

/**
 * Express middleware that lets a request through only if the signed-in user
 * owns the listing in `req.params.id`. Use it after requireAuth.
 *
 * A user owns a listing when one of its owners (opportunity_owners) is a
 * professor row that is linked to their account (professors.user_id) or has
 * the same email as their account. The email match covers listings that were
 * scraped or posted with them as a contact before they first signed in.
 *
 * Returns 404 if the listing doesn't exist and 403 if the user doesn't own it.
 *
 * @type {import("express").RequestHandler}
 */
export async function requireOwner(req, res, next) {
  const user = req.session?.user;
  if (!user) return res.status(401).json({ error: "Unauthorized" });

  try {
    const { rows } = await getPool().query(
      `SELECT EXISTS (
                SELECT 1
                  FROM public.opportunity_owners ow
                  JOIN public.professors p ON p.id = ow.professor_id
                 WHERE ow.opportunity_id = o.id
                   AND (p.user_id = $2 OR ($3 <> '' AND lower(p.email) = lower($3)))
              ) AS is_owner
         FROM public.research_opportunities o
        WHERE o.id = $1`,
      [req.params.id, user.id, user.email ?? ""]
    );

    if (rows.length === 0) return res.status(404).json({ error: "Opportunity not found" });
    if (!rows[0].is_owner) return res.status(403).json({ error: "Forbidden" });
    next();
  } catch (err) {
    console.error("Owner check error:", err);
    res.status(500).json({ error: "Internal server error" });
  }
}
