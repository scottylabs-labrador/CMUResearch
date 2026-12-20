"""Each source's parsing, from fixture files and fake HTTP. No network or database."""
import csv
import io
import socket
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"
sys.path.insert(0, str(ROOT))

from core.db import validate  # noqa: E402
from sources import SOURCES, hcii, scholars, scs  # noqa: E402

NO_NETWORK = patch.object(socket, "create_connection", side_effect=AssertionError("network used"))


class HciiTests(unittest.TestCase):
    def setUp(self):
        self.result = hcii.scrape(input_path=FIXTURES / "hcii_sample.csv")

    def test_rows_are_valid(self):
        self.assertEqual(len(self.result.opportunities), 6)
        self.assertEqual(validate(self.result), [])

    def test_field_mapping(self):
        first = self.result.opportunities[0]
        self.assertEqual(first.source, hcii.SOURCE)
        self.assertTrue(first.project_title)
        self.assertIn(first.pay_type, ("paid", "unpaid", "credit", "unknown"))
        self.assertEqual(first.departments, [hcii.DEPARTMENT])
        self.assertEqual(first.colleges, [hcii.COLLEGE])
        self.assertIsNotNone(first.created_at)
        self.assertTrue(first.contacts and first.contacts[0].email)
        self.assertTrue(first.source_key.startswith(first.created_at.isoformat()))

    def test_source_key_survives_row_moves(self):
        text = (FIXTURES / "hcii_sample.csv").read_text(encoding="utf-8")
        rows = list(csv.DictReader(io.StringIO(text)))
        out = io.StringIO()
        writer = csv.DictWriter(out, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(reversed(rows))  # as if someone sorted the sheet
        forward = {o.source_key: o.project_title for o in hcii.parse(text).opportunities}
        backward = {o.source_key: o.project_title for o in hcii.parse(out.getvalue()).opportunities}
        self.assertEqual(len(forward), 6)
        self.assertEqual(forward, backward)

    def test_blank_timestamp_falls_back_to_row(self):
        text = "Timestamp,Project Title,Your Name,Email Contact\n,Untimed,Ann,ann@andrew.cmu.edu\n"
        result = hcii.parse(text)
        self.assertEqual(result.opportunities[0].source_key, "row:2")
        self.assertIsNone(result.opportunities[0].created_at)

    def test_live_fetch_uses_export_url(self):
        session = MagicMock()
        session.get.return_value.text = (FIXTURES / "hcii_sample.csv").read_text(encoding="utf-8")
        with NO_NETWORK:
            result = hcii.scrape(session=session)
        self.assertEqual(session.get.call_args.args[0], hcii.EXPORT_URL)
        self.assertEqual(len(result.opportunities), 6)


class ScsTests(unittest.TestCase):
    def test_sample_fixture(self):
        result = scs.scrape(input_path=FIXTURES / "scs_sample.csv")
        self.assertGreater(len(result.opportunities), 0)
        self.assertEqual(validate(result), [])
        first = result.opportunities[0]
        self.assertEqual(first.contacts[0].email, "zheyuanh@andrew.cmu.edu")
        self.assertEqual(first.contacts[0].name, "Zheyuan Hu")
        self.assertIn("bimanual", first.description)
        self.assertNotIn("Prerequisite Knowledge", first.description)
        self.assertIsNotNone(first.created_at)

    def test_default_csv_parses_cleanly(self):
        result = scs.scrape()
        self.assertEqual(len(result.opportunities), 44)
        self.assertEqual(validate(result), [])
        departments = {d for o in result.opportunities for d in o.departments}
        self.assertIn("Robotics Institute", departments)
        self.assertNotIn("RI", departments)

    def test_split_details_tolerates_missing_labels(self):
        sections = scs.split_details("Project Contact: A - a@cmu.edu Project Description: Hi")
        self.assertEqual(sections["description"], "Hi")
        self.assertEqual(sections["prereqs"], "")

    def test_links_are_split(self):
        sections = scs.split_details(
            "Link(s) to Relevant Papers: https://x.org/1 https://x.org/2\nProject URLs: https://y.org"
        )
        self.assertEqual(
            scs.find_urls(sections["papers"] + "\n" + sections["urls"]),
            ["https://x.org/1", "https://x.org/2", "https://y.org"],
        )


GROUPS = {"resource": [
    {"discoveryId": 1, "name": "School of Computer Science"},
    {"discoveryId": 2, "name": "Software Engineering Institute"},
    {"discoveryId": 3, "name": "Some Lab"},
]}


def user(i):
    return {"discoveryId": str(i), "firstName": f"First{i}", "lastName": f"Last{i}"}


def detail(i):
    return {
        "emailAddress": {"address": f"P{i}@Andrew.CMU.edu"},
        "positions": [{"department": "Robotics Institute"}],
        "explicitGroupMemberships": [1, 2, 3],
        "tabSummaryAbout": {"value": "<p>Bio</p>", "htmlStripped": "Bio"},
        "embeddableMediaList": [{"url": "https://video"}, "https://plain"],
        "academicAppointments": [{"position": "Professor"}],
        "tags": {"implicit": [{"value": "robots"}, "learning"]},
    }


class ScholarsTests(unittest.TestCase):
    def test_parse_professor(self):
        colleges = scholars.college_by_group(GROUPS)
        prof = scholars.parse_professor(user(7), detail(7), colleges)
        self.assertEqual(prof.name, "First7 Last7")
        self.assertEqual(prof.source_key, "7")
        self.assertEqual(prof.email, "p7@andrew.cmu.edu")
        self.assertEqual(prof.colleges, ["School of Computer Science"])
        self.assertEqual(prof.departments, ["Robotics Institute"])
        self.assertEqual(prof.media, ["https://video", "https://plain"])
        self.assertEqual(prof.tags, ["robots", "learning"])
        self.assertEqual(prof.bio["htmlStripped"], "Bio")

    def test_professors_do_not_share_lists(self):
        colleges = scholars.college_by_group(GROUPS)
        a = scholars.parse_professor(user(1), detail(1), colleges)
        b = scholars.parse_professor(user(2), {}, colleges)
        self.assertEqual(b.colleges, [])
        self.assertEqual(b.tags, [])
        self.assertEqual(a.colleges, ["School of Computer Science"])

    def fake_session(self, total):
        session = MagicMock()
        session.headers = {}

        def post(url, json, **kwargs):
            response = MagicMock()
            if url == scholars.GROUPS_URL:
                response.json.return_value = GROUPS
            else:
                start = json["pagination"]["startFrom"]
                ids = range(start, min(start + scholars.PER_PAGE, total))
                response.json.return_value = {"resource": [user(i) for i in ids]}
            return response

        def get(url, **kwargs):
            response = MagicMock()
            response.json.return_value = detail(int(url.rsplit("/", 1)[1]))
            return response

        session.post.side_effect = post
        session.get.side_effect = get
        return session

    def test_pages_until_short_page(self):
        with NO_NETWORK:
            result = scholars.scrape(session=self.fake_session(60))
        self.assertEqual(len(result.professors), 60)
        self.assertEqual(len({p.source_key for p in result.professors}), 60)
        self.assertEqual(validate(result), [])

    def test_limit_stops_early(self):
        session = self.fake_session(500)
        with NO_NETWORK:
            result = scholars.scrape(session=session, limit=3)
        self.assertEqual(len(result.professors), 3)
        self.assertEqual(session.get.call_count, 3)


class RegistryTests(unittest.TestCase):
    def test_every_source_has_scrape(self):
        for name, module in SOURCES.items():
            self.assertTrue(callable(getattr(module, "scrape", None)), name)


if __name__ == "__main__":
    unittest.main()
