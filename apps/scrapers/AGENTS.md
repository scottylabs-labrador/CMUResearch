# Scrapers

Instructions for coding agents working in `apps/scrapers`. They add to the repository-wide `AGENTS.md`. `CLAUDE.md` here imports this file, so edit this one. Commands below run from the repository root. `README.md` describes the layout and how writes work.

## Never write without asking

`python apps/scrapers/run.py <source> --write` upserts into the PostgreSQL database named by `DATABASE_URL` in `apps/api/config.env`. That is the shared Railway database, not a local copy. Never run `--write`, or call `core.db.write` or `core.db.connect`, without the user asking for that specific run.

Safe to run:
- `run.py <source>` without `--write` (a dry run). It never reads `DATABASE_URL`, but it does fetch live pages and APIs; use `--limit` when trying `scholars`.
- The tests.

To check SQL against a real database, use a disposable local PostgreSQL with `apps/api/db/migrations/` applied, set `DATABASE_URL` in the environment to point at it (the environment wins over `config.env`), and delete it afterwards.

## Setup and tests

```sh
python -m venv apps/scrapers/.venv
python -m pip install -r apps/scrapers/requirements.txt
python -m unittest discover -s apps/scrapers/tests -v
```

Activate the virtual environment before `pip` (`apps/scrapers/.venv/Scripts/Activate.ps1` on Windows, `source apps/scrapers/.venv/bin/activate` elsewhere). The tests use fixtures, fake HTTP sessions and a fake database cursor, and never reach the network or a database. Run them after any change here.

## Conventions

- **Scraping and writing are separate.** A source returns a `ScrapeResult` and never imports `psycopg` or connects to anything. `core/db.py` is the only writer. Nothing connects at import time.
- **`source` / `source_key`.** `source` is the site or spreadsheet a row came from; `source_key` identifies the row within it. Prefer a key that stays the same when the source reorders rows (a form timestamp, a page URL, an API id): a row number changes when someone sorts or inserts rows, and the rerun then overwrites the wrong listing. `core.db.validate` rejects empty or duplicate keys.
- **Columns** follow `apps/api/db/migrations/001_schema.sql`. `pay_type` is one of `paid`, `unpaid`, `credit`, `unknown`. Departments and colleges are names, matched to the catalog tables at write time.
- **Contacts are owners.** Whoever a listing names as a contact can edit and delete it in the app, so pair a name with an email only when the source shows they are the same person. `sources/hcii.py` has an example of a sheet where they often aren't.
- **Unknown contacts.** A contact who isn't in `professors` is left out, a listing with no known contact is not written, and writers never create a professor from a contact. When a source lists postdocs or PhD students as contacts, say so in a comment in the scraper file
- **One profile per person.** The first professor source to add someone keeps them; later sources skip them (`_already_listed` in `core/db.py`). Names may be compared for this, but never to choose a listing's owner.
- **Schema changes** go in `apps/api/db/migrations/`, owned by the API work; ask for them rather than adding a migration here. Writers never create or alter tables.
- **Secrets.** `DATABASE_URL` contains a password. Never print, log or commit it, or move it into code or frontend env vars.
- **Paths** are relative to each file (`Path(__file__).resolve()`), so commands work from any directory.
- **`examples/*.py.txt`** are unfinished drafts kept as text; not runnable.

Changes here need a code owner's approval (`.github/CODEOWNERS`).
