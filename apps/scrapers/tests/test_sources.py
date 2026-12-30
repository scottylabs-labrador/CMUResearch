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
from sources import SOURCES, hcii, hcii_faculty, scholars, scs  # noqa: E402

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

    def contacts(self, *rows):
        """Contacts per listing, for rows of (submitter address, your name, email contact)."""
        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow(["Timestamp", "Email Address", "Project Title", "Your Name", "Email Contact"])
        for i, (submitter, name, contact) in enumerate(rows):
            writer.writerow([f"1/{i + 1}/2026 9:00:00", submitter, f"P{i}", name, contact])
        return [[(c.name, c.email) for c in o.contacts] for o in hcii.parse(out.getvalue()).opportunities]

    def test_people_named_in_the_email_cell(self):
        listed, labelled = self.contacts(
            ("clee@andrew.cmu.edu", "Cara Lee", "abo@andrew.cmu.edu (Ann Bo), clee@andrew.cmu.edu"),
            ("xz9@andrew.cmu.edu", "Xi Zed", "Xi Zed (xz9@andrew.cmu.edu); Faculty Advisor: Ann Bo (abo@andrew.cmu.edu)"),
        )
        self.assertEqual(listed, [("Ann Bo", "abo@andrew.cmu.edu"), ("Cara Lee", "clee@andrew.cmu.edu")])
        self.assertEqual(labelled, [("Xi Zed", "xz9@andrew.cmu.edu"), ("Ann Bo", "abo@andrew.cmu.edu")])

    def test_name_is_not_given_someone_elses_address(self):
        # A professor submits a form with a colleague as the contact, who is named on another row.
        other, unnamed, named = self.contacts(
            ("profsmith@cs.cmu.edu", "Pat Smith", "mlee3@andrew.cmu.edu"),
            ("profsmith@cs.cmu.edu", "Pat Smith", "qqq@andrew.cmu.edu"),
            ("mlee3@andrew.cmu.edu", "Mo Lee", "mlee3@andrew.cmu.edu"),
        )
        self.assertEqual(other, [("Mo Lee", "mlee3@andrew.cmu.edu"), ("Pat Smith", "profsmith@cs.cmu.edu")])
        self.assertEqual(unnamed, [("qqq", "qqq@andrew.cmu.edu"), ("Pat Smith", "profsmith@cs.cmu.edu")])
        self.assertEqual(named, [("Mo Lee", "mlee3@andrew.cmu.edu")])

    def test_one_person_keeps_one_address(self):
        rows = self.contacts(
            ("kimo@cmu.edu", "Kimo Ray (https://kimo.example/)", "kimo@cmu.ed"),
            ("kray@andrew.cmu.edu", "Kimo Ray, PhD", "kray@andrew.cmu.edu"),
        )
        self.assertEqual(rows, [[("Kimo Ray", "kray@andrew.cmu.edu")]] * 2)

    def test_alias_is_not_taken_for_an_andrew_id(self):
        _, cs, alias = self.contacts(
            ("ann@andrew.cmu.edu", "Ann Bo", "ann@andrew.cmu.edu"),
            ("cyrus@andrew.cmu.edu", "Cyrus Fu", "ann@cs.cmu.edu"),
            ("cyrus@andrew.cmu.edu", "Cyrus Fu", "ann@cmu.edu"),
        )
        self.assertEqual(cs[0], ("Ann Bo", "ann@andrew.cmu.edu"))
        self.assertEqual(alias[0], ("ann", "ann@cmu.edu"))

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
        "embeddableMediaList": [
            {"title": "Talk", "description": "", "embedLink": "https://embed/1", "externalLink": "https://video/1"},
            {"title": "Embed only", "embedLink": "https://embed/2"},
        ],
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
        self.assertEqual(prof.media, ["https://video/1", "https://embed/2"])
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


DIRECTORY = """
<h1>Faculty</h1>
<div class="person-teaser"><a href="/people/zoe-rose"><img src="x.jpg"></a>
  <h2><a href="/people/zoe-rose"><span>Zoë Rosé</span></a></h2>
  <h3 class="faculty-content-heading-position">Professor &amp; Director </h3>
  <h3 class="faculty-content-heading-position">Another Institute</h3>
  <div class="person-links"><a href="mailto:Zoe@cmu.edu">Zoe@cmu.edu</a></div></div>
<div class="person-teaser">
  <h2><a href="/people/bo-lee"><span>Bo Lee</span></a></h2>
  <h3 class="faculty-content-heading-position">Assistant Professor</h3></div>
"""
PERSON = """
<ul class="research-areas"><li><a href="/a">Social Computing</a></li><li><a href="/b">Human-Centered AI</a></li></ul>
<div class="person-details panel2"><h4>Advisees</h4><a href="mailto:student@andrew.cmu.edu">Student</a></div>
<div class="person-main"><div class="person-bio"><p>First &amp;
 second.</p><div>More <a href="/x">here</a>.</div></div>
<div class="research-interests"><h2>Research Interests</h2><p>Robots</p></div>
<div class="related-news"><p>Unrelated news</p></div></div>
"""


class HciiFacultyTests(unittest.TestCase):
    def session(self, directory=DIRECTORY, broken=()):
        def get(url, **kwargs):
            if url in broken:
                raise OSError("boom")
            return MagicMock(text=directory if url == hcii_faculty.SOURCE else PERSON)
        return MagicMock(get=MagicMock(side_effect=get))

    def test_field_mapping(self):
        with NO_NETWORK:
            result = hcii_faculty.scrape(session=self.session())
        zoe, bo = result.professors
        self.assertEqual(validate(result), [])
        self.assertEqual((zoe.name, zoe.email), ("Zoë Rosé", "zoe@cmu.edu"))
        self.assertEqual(zoe.source_key, "https://www.hcii.cmu.edu/people/zoe-rose")
        self.assertEqual(zoe.positions[0]["position"], "Professor & Director")
        self.assertEqual(zoe.bio, {"htmlStripped": "First & second.\n\nMore here.\n\nResearch interests: Robots"})
        self.assertEqual(zoe.tags, ["Social Computing", "Human-Centered AI"])
        self.assertIsNone(bo.email)  # not a student's address from the page
        self.assertEqual(result.warnings, ["No email shown for Bo Lee"])

    def test_bad_page_is_skipped(self):
        broken = ["https://www.hcii.cmu.edu/people/zoe-rose"]
        with NO_NETWORK:
            result = hcii_faculty.scrape(session=self.session(broken=broken))
        self.assertEqual([p.name for p in result.professors], ["Bo Lee"])
        self.assertIn("Skipped Zoë Rosé", result.warnings[0])

    def test_changed_layout_is_an_error(self):
        with NO_NETWORK, self.assertRaises(ValueError):
            hcii_faculty.scrape(session=self.session(directory="<h1>Faculty</h1>"))


class RegistryTests(unittest.TestCase):
    def test_every_source_has_scrape(self):
        for name, module in SOURCES.items():
            self.assertTrue(callable(getattr(module, "scrape", None)), name)


if __name__ == "__main__":
    unittest.main()
