"""The PostgreSQL writer against a fake connection, and the run.py dry-run guard."""
import contextlib
import io
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import run  # noqa: E402
from core import db  # noqa: E402
from core.models import Contact, Opportunity, Professor, ScrapeResult  # noqa: E402
from sources import SOURCES  # noqa: E402


class FakeCursor:
    """Answers the writer's queries from small in-memory tables."""

    def __init__(self, departments=(), colleges=(), professor_emails=None, existing=(), stored=()):
        self.calls = []
        self.departments = {name.lower(): f"dept-{i}" for i, name in enumerate(departments)}
        self.colleges = {name.lower(): f"col-{i}" for i, name in enumerate(colleges)}
        self.professor_emails = dict(professor_emails or {})
        self.existing = set(existing)  # (source, source_key) already in the database
        self.stored = list(stored)  # (source, source_key, name, email) of professors already there
        self._next = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        self.calls.append((sql, params))
        text = " ".join(sql.split())
        if text.startswith("INSERT INTO research_opportunities") or text.startswith("INSERT INTO professors"):
            key = (params["source"], params["source_key"])
            self._next = [(params["id"], key not in self.existing)]
            self.existing.add(key)
            if text.startswith("INSERT INTO professors") and params["email"]:
                self.professor_emails[params["email"].lower()] = params["id"]
        elif text.startswith("SELECT source, source_key, name, email FROM professors"):
            self._next = self.stored
        elif text.startswith("SELECT id FROM departments"):
            found = self.departments.get(params[0])
            self._next = [(found,)] if found else []
        elif text.startswith("SELECT id FROM colleges"):
            found = self.colleges.get(params[0])
            self._next = [(found,)] if found else []
        elif "lower(email) = %s" in text:
            found = self.professor_emails.get(params[0])
            self._next = [(found,)] if found else []
        else:
            self._next = []

    def fetchone(self):
        return self._next[0] if self._next else None

    def fetchall(self):
        return list(self._next)

    def sql(self, prefix):
        return [(s, p) for s, p in self.calls if " ".join(s.split()).startswith(prefix)]


class FakeConnection:
    def __init__(self, cursor):
        self._cursor = cursor
        self.transactions = 0

    @contextlib.contextmanager
    def transaction(self):
        self.transactions += 1
        yield

    def cursor(self):
        return self._cursor


def sample():
    return ScrapeResult(
        professors=[Professor(name="Ann Prof", source="scholars", source_key="1",
                              email="ann@andrew.cmu.edu", departments=["Robotics Institute"])],
        opportunities=[Opportunity(
            project_title="Robots", source="sheet", source_key="r1", pay_type="paid",
            contacts=[Contact("Ann", "ann@cs.cmu.edu")],
            departments=["Robotics Institute", "Nowhere"], colleges=["School of Computer Science"],
        )],
    )


class WriterTests(unittest.TestCase):
    def test_upserts_and_links_in_one_transaction(self):
        cursor = FakeCursor(departments=["Robotics Institute"], colleges=["School of Computer Science"])
        conn = FakeConnection(cursor)
        report = db.write(conn, sample())

        self.assertEqual(conn.transactions, 1)
        self.assertEqual(report.inserted["professors"], 1)
        self.assertEqual(report.inserted["research_opportunities"], 1)
        self.assertEqual(report.unknown_departments, {"Nowhere"})
        # ann@cs.cmu.edu matched ann@andrew.cmu.edu by Andrew ID
        owners = cursor.sql("INSERT INTO opportunity_owners")
        self.assertEqual([params[1] for _, params in owners], [db.make_id("professors", "scholars", "1")])
        upsert = cursor.sql("INSERT INTO research_opportunities")[0][0]
        self.assertIn("ON CONFLICT (source, source_key) DO UPDATE", upsert)

    def test_skips_a_listing_with_no_known_contact(self):
        ann, grad = Contact("Ann", "ann@andrew.cmu.edu"), Contact("Grad", "grad@andrew.cmu.edu")
        listings = [
            Opportunity(project_title=title, source="s", source_key=title, contacts=contacts)
            for title, contacts in (
                ("Known", [ann]), ("Unknown", [grad]), ("Mixed", [ann, grad]),
                ("No email", [Contact("Bob")]), ("No contact", []),
            )
        ]
        cursor = FakeCursor(professor_emails={"ann@andrew.cmu.edu": "ann-id"})
        report = db.write(FakeConnection(cursor), ScrapeResult(opportunities=listings))
        written = [p["project_title"] for _, p in cursor.sql("INSERT INTO research_opportunities")]
        self.assertEqual(written, ["Known", "Mixed", "No contact"])
        self.assertEqual(report.skipped_opportunities, [
            ("Unknown", ["grad@andrew.cmu.edu"]), ("No email", ["Bob"]),
        ])
        self.assertEqual(report.left_out_contacts, [("Mixed", ["grad@andrew.cmu.edu"])])
        owners = cursor.sql("INSERT INTO opportunity_owners")
        self.assertEqual([params[1] for _, params in owners], ["ann-id", "ann-id"])
        self.assertEqual(cursor.sql("INSERT INTO professors"), [])

    def test_matches_andrew_ids_but_not_aliases(self):
        cases = [
            ("ann@andrew.cmu.edu", "ann@cs.cmu.edu", True),
            ("ann@cs.cmu.edu", "ann@andrew.cmu.edu", True),
            ("ann@cmu.edu", "Ann@cmu.edu", True),
            ("ann@andrew.cmu.edu", "ann@cmu.edu", False),
            ("ann@cmu.edu", "ann@andrew.cmu.edu", False),
        ]
        for stored, listed, matches in cases:
            with self.subTest(stored=stored, listed=listed):
                listing = Opportunity(project_title="A", source="s", source_key="1", contacts=[Contact("Ann", listed)])
                cursor = FakeCursor(professor_emails={stored: "ann-id"})
                report = db.write(FakeConnection(cursor), ScrapeResult(opportunities=[listing]))
                self.assertEqual(len(cursor.sql("INSERT INTO opportunity_owners")), int(matches))
                self.assertEqual(len(report.skipped_opportunities), int(not matches))

    def test_professor_source_takes_over_a_contact_row(self):
        cursor = FakeCursor(professor_emails={"ann@andrew.cmu.edu": "contact-row"})
        db.write(FakeConnection(cursor), sample())
        (_, params), = cursor.sql("UPDATE professors SET source")
        self.assertEqual(params, {"id": "contact-row", "source": "scholars", "source_key": "1"})

    def test_a_person_another_source_added_is_left_alone(self):
        stored = [
            ("scholars", "1", "Ann Prof", "ann@andrew.cmu.edu"),
            ("scholars", "2", "Zoë  Rosé", "zr1@andrew.cmu.edu"),
            ("hcii", "3", "Bo Lee", "bo@cmu.edu"),
        ]
        rows = [("1", "Annie Prof", "ann@cs.cmu.edu"), ("2", "Zoe Rose", "zoe@cmu.edu"),
                ("3", "Bo Lee", "bo@cmu.edu"), ("4", "Cy New", None)]
        cursor = FakeCursor(existing=[("hcii", "3")], stored=stored)
        report = db.write(FakeConnection(cursor), ScrapeResult(professors=[
            Professor(name=name, source="hcii", source_key=key, email=email) for key, name, email in rows
        ]))
        self.assertEqual(report.already_listed, [
            ("Annie Prof", "ann@cs.cmu.edu", "ann@andrew.cmu.edu"),
            ("Zoe Rose", "zoe@cmu.edu", "zr1@andrew.cmu.edu"),
        ])
        self.assertEqual(report.updated["professors"], 1)   # its own row is refreshed
        self.assertEqual(report.inserted["professors"], 1)

    def test_same_name_twice_in_one_source_is_two_people(self):
        cursor = FakeCursor(stored=[("s", "1", "Bo Lee", "bo1@andrew.cmu.edu")])
        report = db.write(FakeConnection(cursor), ScrapeResult(professors=[
            Professor(name="Bo Lee", source="s", source_key="2", email="bo2@andrew.cmu.edu"),
        ]))
        self.assertEqual(report.inserted["professors"], 1)
        self.assertEqual(report.already_listed, [])

    def test_short_department_names_match_the_catalog(self):
        cursor = FakeCursor(departments=["Physics Department", "School of Drama"])
        professor = Professor(name="A", source="s", source_key="1", departments=["Physics", "Drama", "Libraries"])
        report = db.write(FakeConnection(cursor), ScrapeResult(professors=[professor]))
        self.assertEqual(report.links["professor_departments"], 2)
        self.assertEqual(report.unknown_departments, {"Libraries"})

    def test_rerun_updates_instead_of_inserting(self):
        cursor = FakeCursor()
        db.write(FakeConnection(cursor), sample())
        report = db.write(FakeConnection(cursor), sample())
        self.assertEqual(report.inserted["research_opportunities"], 0)
        self.assertEqual(report.updated["research_opportunities"], 1)
        ids = {p["id"] for _, p in cursor.sql("INSERT INTO research_opportunities")}
        self.assertEqual(len(ids), 1)

    def test_refuses_invalid_results(self):
        bad = ScrapeResult(opportunities=[Opportunity(project_title="A", source="s", source_key="")])
        cursor = FakeCursor()
        with self.assertRaises(ValueError):
            db.write(FakeConnection(cursor), bad)
        self.assertEqual(cursor.calls, [])


class RunTests(unittest.TestCase):
    def run_cli(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = run.main(list(args))
        return code, out.getvalue()

    def test_dry_run_never_connects(self):
        with patch.object(db, "connect", side_effect=AssertionError("connected")), \
             patch.object(run, "database_url", side_effect=AssertionError("read config")):
            code, out = self.run_cli("scs", "--limit", "2")
        self.assertEqual(code, 0)
        self.assertIn("scs: 2 opportunities", out)
        self.assertIn("Dry run", out)

    def test_write_connects_after_scraping(self):
        contacts = {c.email.lower(): c.email for o in SOURCES["scs"].scrape().opportunities[:2] for c in o.contacts}
        cursor = FakeCursor(professor_emails=contacts)
        with patch.object(run, "database_url", return_value="postgresql://test"), \
             patch.object(db, "connect", return_value=FakeConnection(cursor)) as connect:
            conn = connect.return_value
            conn.close = lambda: None
            code, out = self.run_cli("scs", "--write", "--limit", "3")
        self.assertEqual(code, 0)
        connect.assert_called_once_with("postgresql://test")
        self.assertIn("research_opportunities: 3 inserted, 0 updated", out)


if __name__ == "__main__":
    unittest.main()
