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


class FakeCursor:
    """Answers the writer's queries from small in-memory tables."""

    def __init__(self, departments=(), colleges=(), professor_emails=None, existing=()):
        self.calls = []
        self.departments = {name.lower(): f"dept-{i}" for i, name in enumerate(departments)}
        self.colleges = {name.lower(): f"col-{i}" for i, name in enumerate(colleges)}
        self.professor_emails = dict(professor_emails or {})
        self.existing = set(existing)  # (source, source_key) already in the database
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
        elif text.startswith("SELECT id FROM departments"):
            found = self.departments.get(params[0])
            self._next = [(found,)] if found else []
        elif text.startswith("SELECT id FROM colleges"):
            found = self.colleges.get(params[0])
            self._next = [(found,)] if found else []
        elif "lower(email) = %s" in text:
            found = self.professor_emails.get(params[0])
            self._next = [(found,)] if found else []
        elif "split_part" in text:
            local = params[0]
            self._next = [(pid,) for email, pid in self.professor_emails.items()
                          if email.split("@")[0] == local and email.endswith("cmu.edu")]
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
            contacts=[Contact("Ann", "ann@cs.cmu.edu"), Contact("Grad", "grad@andrew.cmu.edu")],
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
        self.assertEqual(report.unmatched_contacts, {"grad@andrew.cmu.edu"})
        # ann@cs.cmu.edu matched ann@andrew.cmu.edu by Andrew ID
        owners = cursor.sql("INSERT INTO opportunity_owners")
        self.assertEqual(len(owners), 1)
        self.assertEqual(owners[0][1][1], db.make_id("professors", "scholars", "1"))
        upsert = cursor.sql("INSERT INTO research_opportunities")[0][0]
        self.assertIn("ON CONFLICT (source, source_key) DO UPDATE", upsert)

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
        cursor = FakeCursor()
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
