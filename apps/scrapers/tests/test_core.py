"""Settings, text helpers and validation. No network or database."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core import config, normalize  # noqa: E402
from core.db import make_id, validate  # noqa: E402
from core.models import Opportunity, Professor, ScrapeResult  # noqa: E402


class ConfigTests(unittest.TestCase):
    def write_env(self, text):
        handle = tempfile.NamedTemporaryFile("w", suffix=".env", delete=False, encoding="utf-8")
        handle.write(text)
        handle.close()
        self.addCleanup(os.unlink, handle.name)
        return handle.name

    def test_reads_database_url_from_config_file(self):
        path = self.write_env('# comment\nPORT=5050\nexport DATABASE_URL="postgresql://u:p@h/db?x=1"\n')
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(config.database_url(path), "postgresql://u:p@h/db?x=1")

    def test_environment_wins(self):
        path = self.write_env("DATABASE_URL=postgresql://file/db\n")
        with patch.dict(os.environ, {"DATABASE_URL": "postgresql://env/db"}):
            self.assertEqual(config.database_url(path), "postgresql://env/db")

    def test_missing_url_raises_without_leaking(self):
        path = self.write_env("DATABASE_URL=\n")
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(config.ConfigError):
                config.database_url(path)

    def test_translates_node_only_sslmode(self):
        with patch.dict(os.environ, {"DATABASE_URL": "postgresql://h/db?sslmode=no-verify&x=1"}):
            self.assertEqual(config.database_url(), "postgresql://h/db?sslmode=require&x=1")

    def test_default_path_is_api_config(self):
        self.assertEqual(config.API_CONFIG, ROOT.parent / "api" / "config.env")


class NormalizeTests(unittest.TestCase):
    def test_pay_type(self):
        cases = {
            "Independent Study": "credit",
            "Independent Study, Paid": "paid",
            "Paid": "paid",
            "Independent Study, Research Volunteer": "credit",
            "Voluntary": "unpaid",
            "Unpaid": "unpaid",
            "": "unknown",
            "Research Assistant": "unknown",
        }
        for text, expected in cases.items():
            self.assertEqual(normalize.pay_type(text), expected, text)

    def test_find_urls_dedupes_and_trims(self):
        text = "See https://a.edu/x. and (https://b.org/y) https://a.edu/x"
        self.assertEqual(normalize.find_urls(text), ["https://a.edu/x", "https://b.org/y"])

    def test_clean(self):
        self.assertEqual(normalize.clean("  a\xa0\t b \n  c  "), "a b\nc")

    def test_parse_local_datetime_is_campus_time(self):
        value = normalize.parse_local_datetime("11/7/2023 4:04:54", ("%m/%d/%Y %H:%M:%S",))
        self.assertEqual(value.utcoffset().total_seconds(), -5 * 3600)
        self.assertIsNone(normalize.parse_local_datetime("soon", ("%m/%d/%Y",)))


class ValidateTests(unittest.TestCase):
    def test_flags_duplicates_and_missing_keys(self):
        result = ScrapeResult(
            opportunities=[
                Opportunity(project_title="A", source="s", source_key="k"),
                Opportunity(project_title="B", source="s", source_key="k"),
                Opportunity(project_title="C", source="s", source_key=""),
                Opportunity(project_title="D", source="s", source_key="d", pay_type="maybe"),
            ],
            professors=[Professor(name="", source="s", source_key="p")],
        )
        problems = "\n".join(validate(result))
        self.assertIn("share source_key 'k'", problems)
        self.assertIn("'C' has no source or source_key", problems)
        self.assertIn("pay_type 'maybe'", problems)
        self.assertIn("has no name", problems)

    def test_clean_result_has_no_problems(self):
        result = ScrapeResult(opportunities=[Opportunity(project_title="A", source="s", source_key="1")])
        self.assertEqual(validate(result), [])

    def test_ids_are_stable_and_scoped(self):
        self.assertEqual(make_id("t", "s", "k"), make_id("t", "s", "k"))
        self.assertNotEqual(make_id("t", "s", "k"), make_id("u", "s", "k"))
        self.assertNotEqual(make_id("t", "s", "k"), make_id("t", "s2", "k"))


if __name__ == "__main__":
    unittest.main()
