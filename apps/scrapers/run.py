"""Run one scraper. Dry run by default: nothing touches the database without --write.

    python apps/scrapers/run.py hcii                   # scrape and print a summary
    python apps/scrapers/run.py hcii --json out.json   # also save every row
    python apps/scrapers/run.py hcii --write           # upsert into PostgreSQL

Run `scholars` before the listing sources: contacts are linked only to professors
that already exist.
"""
import argparse
import inspect
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from core import db  # noqa: E402
from core.config import database_url  # noqa: E402
from sources import SOURCES  # noqa: E402


def parse_args(argv):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("source", choices=sorted(SOURCES), help="which scraper to run")
    parser.add_argument("--write", action="store_true", help="upsert the rows into PostgreSQL")
    parser.add_argument("--json", metavar="PATH", help="save every scraped row to this JSON file")
    parser.add_argument("--input", metavar="PATH", help="read this local file instead of the default input")
    parser.add_argument("--limit", type=int, metavar="N", help="keep only the first N rows (for trying a source out)")
    return parser.parse_args(argv)


def scrape(module, args):
    kwargs = {"input_path": args.input}
    if args.limit and "limit" in inspect.signature(module.scrape).parameters:
        kwargs["limit"] = args.limit
    result = module.scrape(**kwargs)
    if args.limit:
        result.opportunities = result.opportunities[:args.limit]
        result.professors = result.professors[:args.limit]
    return result


def print_summary(name, result, problems):
    print(f"{name}: {len(result.opportunities)} opportunities, {len(result.professors)} professors")
    for warning in result.warnings:
        print(f"  warning: {warning}")
    for problem in problems:
        print(f"  PROBLEM: {problem}")
    sample = (result.opportunities or result.professors)[:1]
    if sample:
        first = result.to_json()["opportunities" if result.opportunities else "professors"][0]
        print("  first row:")
        print("    " + json.dumps(first, ensure_ascii=False, indent=2)[:1500].replace("\n", "\n    "))


def print_report(report):
    for kind in sorted(set(report.inserted) | set(report.updated)):
        print(f"  {kind}: {report.inserted[kind]} inserted, {report.updated[kind]} updated")
    for table, count in sorted(report.links.items()):
        print(f"  {table}: {count} links ensured")
    if report.unknown_departments:
        print(f"  departments not in the catalog: {', '.join(sorted(report.unknown_departments))}")
    if report.unknown_colleges:
        print(f"  colleges not in the catalog: {', '.join(sorted(report.unknown_colleges))}")
    if report.unmatched_contacts:
        print(f"  {len(report.unmatched_contacts)} contacts matched no professor (not linked)")


def main(argv=None):
    args = parse_args(sys.argv[1:] if argv is None else argv)
    result = scrape(SOURCES[args.source], args)
    problems = db.validate(result)
    print_summary(args.source, result, problems)

    if args.json:
        Path(args.json).write_text(json.dumps(result.to_json(), ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"  saved rows to {args.json}")
    if problems:
        print("Not writing: fix the problems above first.")
        return 1
    if not args.write:
        print("Dry run: nothing was written. Add --write to upsert into PostgreSQL.")
        return 0

    conn = db.connect(database_url())
    try:
        report = db.write(conn, result)
    finally:
        conn.close()
    print("Written to PostgreSQL:")
    print_report(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
