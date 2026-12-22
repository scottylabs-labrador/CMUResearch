# PostgreSQL development

This directory owns the PostgreSQL connection (`postgres.js`) and the shared
SQL migration history for the API and scrapers. The API and Better Auth store
everything in PostgreSQL. The team develops against the shared Railway
database: `DATABASE_URL` in `apps/api/config.env` holds its public URL, ending
in `?sslmode=no-verify` (Railway's proxy uses a self-signed certificate, so
`sslmode=require` fails). Anything you run writes to that shared data.

Applied migrations:

- `001_schema.sql`: Better Auth's tables (`user`, `session`, `account`,
  `verification`) and the app's: `colleges`, `departments`, `professors`,
  `research_opportunities`, and their junction tables. It keeps its own
  `BEGIN`/`COMMIT` because it was applied before migration markers were added;
  new migrations leave them out, since the runner wraps each one in a
  transaction.
- `002_seed_colleges_departments.sql`: the college and department catalog that
  listings and professors are tagged with.

## Optional: a local database

The steps below set up a private PostgreSQL on your computer, for trying
migrations without touching shared data. Use Node.js 22.12 or newer and install PostgreSQL directly on your computer (no
Docker required). Use the same PostgreSQL major version as Railway when the
production PostgreSQL service is provisioned. PostgreSQL 18 is suitable for
starting locally. Include the PostgreSQL command-line tools in your PATH, or
use SQL Shell/pgAdmin supplied by the installer.

From an administrator's `psql` session (`psql -U postgres -d postgres`):

```sql
CREATE ROLE researchstarter LOGIN;
\password researchstarter
CREATE DATABASE researchstarter_dev OWNER researchstarter;
```

The password prompt avoids putting the password in SQL history. Each developer
has their own local database and credentials. These statements are one-time
setup, not migrations, and must not be run against production.

From the repository root, run `npm ci`. Copy `apps/api/config.env.example` to
`apps/api/config.env` if it does not exist. If it already exists, add only the
`DATABASE_URL` entry; preserve your existing authentication settings.
Replace `CHANGE_ME` with your local password, URL-encoding special characters.
The file is ignored by Git. Database-only commands do not need OAuth settings.

```sh
npm run db:check
npm run db:migrate -- up
```

The first command runs `SELECT 1` without changing data. The second applies
pending migrations and creates the runner's `pgmigrations` tracking table.
A second `up` has nothing to do.
Both commands accept an externally set `DATABASE_URL` in preference to the
local file. Never put this secret in a frontend `VITE_*` variable.

## Making a schema change

From the repository root:

```sh
npm run db:migrate -- create create-opportunities
```

This creates a timestamped `.sql` file in `apps/api/db/migrations/`. Fill in its
`-- Up Migration` and `-- Down Migration` sections. For example (illustration
only; this is not the agreed application schema):

```sql
-- Up Migration
CREATE TABLE example_items (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  title text NOT NULL
);

-- Down Migration
DROP TABLE example_items;
```

Apply and test against your local development database:

```sh
npm run db:migrate -- up
npm run db:migrate -- down 1
npm run db:migrate -- up
```

`down` can delete data; use it only on disposable development data. Keep schema
changes and the code using them in the same PR. Commit migrations and the root
lockfile, but not credentials. Never edit a migration already applied in a
shared environment: add a follow-up migration instead. Leave transaction and
locking defaults enabled unless a reviewed PostgreSQL operation requires an
exception. A failed migration should block deployment.

When parallel branches add migrations, rebase before merging and test the full
history on a fresh development database. The runner checks timestamp order;
if an earlier migration lands after your local one, rebuild your disposable
database and replay the history. Do not disable order checks to hide the issue.

Future PRs should supply development seed data separately from migrations and
test both fresh installation and upgrades. There is intentionally no destructive
reset command in this bootstrap.

## API and scraper conventions

- `server.js` creates the API's one pool with `initPool()` at startup; routes and
  middleware get it with `getPool()` from `db/postgres.js`. Scripts that run on
  their own (such as `scripts/check-postgres.js`) use `createPostgresPool()`.
  Use parameterized queries (`$1`, `$2`, etc.). A transaction must use one
  checked-out client, released in a `finally` block.
- Keep the PostgreSQL schema history here even when a Python scraper needs a
  new table. Run migrations with the Node tooling before running that writer;
  writers should not create or alter tables themselves.
- Future Python writers should use a PostgreSQL driver and the same
  `DATABASE_URL` convention. They must explicitly load their environment;
  Python does not automatically read the API's `config.env`. Add the driver and
  environment handling with the writer implementation.
- Better Auth's tables are part of `001_schema.sql`. When upgrading Better Auth,
  compare its schema tooling's output with these tables and add a migration for
  any difference, rather than letting it migrate the database itself. Its
  `"user"` table is quoted and has camelCase columns.

## Deploying on Railway

The PostgreSQL service exists in Railway. Set the deployed backend's
`DATABASE_URL` to its private connection URL, which only works inside the
Railway project. With the repository root
as the service root, the pre-deploy command will be `npm run db:migrate -- up`;
with `apps/api` as the working directory, the same command uses the workspace's
script directly. Both `pg` and `node-pg-migrate` are runtime dependencies so the
command remains available when development dependencies are omitted.

Use compatible additive migrations while old API instances are running.
Production fixes should normally be new forward migrations rather than `down`.

References: [node-postgres queries](https://node-postgres.com/features/queries),
[node-pg-migrate](https://salsita.github.io/node-pg-migrate/), and
[Railway pre-deploy commands](https://docs.railway.com/deployments/pre-deploy-command).
