# CMU Research

Instructions for coding agents working in this repository. `CLAUDE.md` imports this file, so edit this one.

A site that collects CMU research opportunities in one place. An npm-workspaces monorepo; read `README.md` for setup.

| Directory | What it is |
|---|---|
| `apps/web` | React, TypeScript, Tailwind and Vite frontend (port 3000) |
| `apps/api` | Express API with better-auth and PostgreSQL (port 5050). Migrations in `db/migrations/` |
| `apps/scrapers` | Python scrapers and database writers. Read `apps/scrapers/AGENTS.md` before touching anything there |
| `docs` | `frontend-design.md`: tokens, components, page patterns and design decisions |

## Commands

Run npm commands from the repository root, not inside `apps/*`.

```sh
npm ci                # install (one lockfile for web and API)
npm run dev           # web app
npm run server        # API; needs apps/api/config.env
npm run build         # production build of the web app
npm run lint          # ESLint
npm run db:check      # PostgreSQL connection check (read-only); needs DATABASE_URL
```

**Checking a change.** There is no CI. ESLint only lints `.js`/`.jsx`, and TypeScript isn't installed, so nothing type-checks the `.tsx` code and `vite build` doesn't either. Run `npm run build` and `npm run lint`, then check the change in the browser. For scraper changes, run the Python tests (see `apps/scrapers/AGENTS.md`).

**Mock mode.** To run the frontend without the API or sign-in, put `VITE_DEV_BYPASS_AUTH=true` (and optionally `VITE_DEV_MOCK_ROLE=professor`) in `apps/web/.env.local`. The app then uses a mock user and mock listings from `apps/web/src/data/devMock*.ts`. It only exists under `npm run dev`. Saves still go to the real API.

## Don't

- Commit secrets: `apps/api/config.env`, `.env*` files or `apps/scrapers/private.json`. All are gitignored; keep it that way.
- Run scraper writers or `delete_script.py`. They write to the real database.
- Run `npm run db:migrate`, or write test data, without asking. `DATABASE_URL` in `config.env` is the shared Railway database; there is no separate dev database.
- Push to `main` or force-push. Open a PR (see below).

## Frontend

Read `docs/frontend-design.md` before changing UI, and update it in the same PR when you change a token, a shared component or a page pattern.

- Use the token classes (`bg-canvas`, `text-ink-muted`, `bg-accent-strong`), never raw hex values.
- Spacing and radii are in pixels on a 4px grid (`p-4` = 16px), not Tailwind's default rem steps. The root font size is 14px.
- Build from `src/components/ui/` (`Button`, `ButtonLink`, `Surface`, `Modal`, …). Icons beside text come from `src/components/ui/icons.tsx`.
- `src/pages/deprecatedMainPage.tsx` is unrouted and kept for reference. Don't build on it.

## API and data

- Data lives in PostgreSQL on Railway. The schema is in `apps/api/db/migrations/`: `001_schema.sql` creates the tables, `002_seed_colleges_departments.sql` fills the college and department catalog. Change the schema with a new migration, never by editing an applied one. See `apps/api/db/README.md`.
- Better Auth's `"user"` table is quoted and has camelCase columns (`"andrewId"`). The other tables are snake_case.
- Routes get the one shared pool with `getPool()` from `apps/api/db/postgres.js`. Use parameterized queries, and one checked-out client per transaction.
- The API returns column names (`project_title`, `pay_type`). `toResearch()` in `apps/web/src/lib/opportunities.ts` and `toProfessor()` in `lib/professors.ts` map them to the UI types. Frontend requests use relative `/api/...` URLs through the Vite proxy.
- A listing's contacts are its owners: `opportunity_owners` rows pointing at `professors`. Posting a listing makes the poster and each contact an owner, creating a professor row (`source = 'app'`) for any email not already there.
- Auth:
  - Reads (`GET` on `/opportunities`, `/professors`, `/catalog`) are public.
  - `/users/:id` routes need a session, and only for your own id.
  - `POST /opportunities` needs a professor: `isProfessor`, which the server computes from the `affiliations` claim (faculty or staff).
  - `PATCH` and `DELETE` on `/opportunities/:id` are owners only (`middleware/requireOwner.js`): an owner's professor row is linked to your account (`professors.user_id`) or has your sign-in email.
- College and department names must match the catalog tables; the API rejects unknown names with 400. `GET /catalog` serves them, cached in API memory and by browsers for an hour, so restart the API after a migration changes them. The form and search filters load them through `lib/catalog.ts`.
- The scrapers' move to PostgreSQL is a separate change. Check `apps/scrapers/AGENTS.md` for what they write to.

## Known issues

- The Year sort on the search page is shown but doesn't sort.
- Professors can't edit a listing from the UI: `PATCH /opportunities/:id` exists, but the dashboard has no edit form.
- Keycloak doesn't send the `class`, `colleges` or `departments` claims yet, so those `"user"` columns stay empty.
- If sign-in takes longer than 5 minutes, Better Auth's state cookie expires and the callback fails: the browser lands on the API at `localhost:5050/`, which shows a 404.

## Git and PRs

- `main` is protected: one approval, and the latest push must be approved by someone other than its pusher. Authors can't approve their own PRs.
- Changes to `apps/api`, `apps/scrapers`, `.github`, `package.json` files, the lockfile or `.gitignore` need a code owner's approval (`.github/CODEOWNERS`).
- Keep each PR to one change. Don't commit or push unless asked.
