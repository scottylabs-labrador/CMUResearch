# CMU research scrapers

Python scrapers that collect research opportunities and professors and upsert them into the PostgreSQL database described in [apps/api/db/README.md](../api/db/README.md). Originally imported from [cmu-research-backend](https://github.com/scottylabs-labrador/cmu-research-backend) (attribution in [UPSTREAM.md](UPSTREAM.md)). The old MongoDB writers were removed; they're in git history.

## Setup

From the repository root:

```sh
python -m venv apps/scrapers/.venv
```

Activate it (`apps/scrapers/.venv/Scripts/Activate.ps1` in PowerShell, `source apps/scrapers/.venv/bin/activate` elsewhere), then:

```sh
python -m pip install -r apps/scrapers/requirements.txt
python -m unittest discover -s apps/scrapers/tests -v
```

Writing needs `DATABASE_URL`. It's read from the environment, or else from `apps/api/config.env`, the same file the API uses. Nothing else to configure.

## Running a scraper

Every run is a **dry run unless you pass `--write`**: it scrapes, checks the rows and prints a summary, without connecting to the database.

```sh
python apps/scrapers/run.py hcii                    # dry run: summary and first row
python apps/scrapers/run.py hcii --json hcii.json   # dry run, saving every row
python apps/scrapers/run.py scholars --limit 5      # try a source on a few rows
python apps/scrapers/run.py hcii --write            # upsert into PostgreSQL
```

| Source | Reads | Writes |
| --- | --- | --- |
| `scholars` | CMU Scholars API, live | `professors`, `professor_departments`, `professor_colleges` |
| `hcii_faculty` | HCII faculty directory and each person's page, live | `professors`, `professor_departments`, `professor_colleges` |
| `hcii` | HCII Google Form response sheet, live (CSV export) | `research_opportunities` and its links |
| `scs` | `sources/data/scs_undergrad_opportunities.csv`, a manual export (the SCS page needs a CMU login); `--input` takes a newer one | `research_opportunities` and its links |

Write `scholars` first, then `hcii_faculty`, then the listings: a listing is skipped when none of its contacts are in `professors`.

## How writes work

- Each run is one transaction: it all lands or none of it does.
- Rows are upserted on `(source, source_key)`. `source` is the site or sheet a row came from; `source_key` identifies the row within it. Rerunning updates rows instead of duplicating them. IDs are derived from `source` and `source_key`, so a row keeps its ID across reruns and database rebuilds.
- `created_at` comes from the source's own date (the form timestamp, the sheet's Date Added) when there is one.
- Departments and colleges are matched by name to the catalog tables. "Physics" also finds "Physics Department", and "Drama" finds "School of Drama". Missing names are listed in the output, not created; the catalog comes from `002_seed_colleges_departments.sql`.
- Contacts become the listing's owners (`opportunity_owners` → `professors`), and owners can edit and delete it in the app. A contact is matched to a professor with the same email, or the same Andrew ID at `@andrew.cmu.edu` and `@cs.cmu.edu`. An `@cmu.edu` address is an alias, so it only matches exactly. Contacts with no match are left out, and a listing whose contacts all have no match is skipped, because whether postdocs and PhD students can own listings is undecided. The output names both. Listings with no contact at all are kept. When the API has already made a `source = 'app'` row for someone `scholars` finds later, `scholars` takes over that row.
- Each person keeps one profile. A professor another source already added is left as they are and listed in the output, matched by email (same rules as above) or by full name. The name rule only stops a second profile; it never makes anyone an owner.
- Links are only added. Nothing is deleted.

Writers never create or alter tables. Schema changes go in `apps/api/db/migrations/`.

## Layout

| Path | What it is |
| --- | --- |
| `run.py` | The command above |
| `core/models.py` | `Opportunity`, `Professor` and `ScrapeResult`, the rows a scraper returns |
| `core/db.py` | Validation, IDs and the PostgreSQL upserts |
| `core/config.py` | Finds `DATABASE_URL` |
| `core/normalize.py`, `core/http.py` | Shared text helpers and an HTTP session with timeouts |
| `sources/*.py` | One module per source, each with `scrape()`; registered in `sources/__init__.py` |
| `tests/` | Offline tests; `tests/fixtures/` holds small sample inputs |
| `examples/*.py.txt` | Unfinished upstream drafts (BME scraper, template), kept as text; not runnable |

## Adding a source

1. Add `sources/<name>.py` with `scrape(session=None, input_path=None)` that returns a `ScrapeResult`. Keep parsing in functions that take text or JSON, so tests can feed them fixtures.
2. Pick a `source` (the site or sheet URL) and a `source_key` that stays the same when the source reorders its rows.
3. Register it in `sources/__init__.py` and add tests in `tests/test_sources.py`.
4. Check it with a dry run before anyone runs `--write`.

There are no scheduled runs; scrapers are run by hand.
