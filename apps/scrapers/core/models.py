"""Rows a scraper produces, shaped after the tables in apps/api/db/migrations/001_schema.sql.

Scrapers build these objects and never touch the database. `core.db` writes them.
Departments and colleges are names; the writer links them to the catalog tables.
"""
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Optional


@dataclass
class Contact:
    """A person named on a listing. The writer makes them its owner, so name and email must be the same person."""
    name: str
    email: Optional[str] = None


@dataclass
class Opportunity:
    project_title: str
    source: str           # the website or spreadsheet the row came from
    source_key: str       # where in that source the row came from; unique per source
    description: str = ""
    desired_skill_level: Optional[str] = None
    pay_type: str = "unknown"          # paid, unpaid, credit or unknown
    position: Optional[str] = None
    prereqs: list = field(default_factory=list)
    relevant_links: list = field(default_factory=list)
    source_url: Optional[str] = None
    time_commitment: Optional[str] = None
    anticipated_end_date: Optional[str] = None
    keywords: list = field(default_factory=list)
    created_at: Optional[datetime] = None   # when the source says it was added; None keeps the database's
    contacts: list = field(default_factory=list)      # Contact objects
    departments: list = field(default_factory=list)   # department names
    colleges: list = field(default_factory=list)      # college names


@dataclass
class Professor:
    name: str
    source: str
    source_key: str
    email: Optional[str] = None
    bio: dict = field(default_factory=dict)
    media: list = field(default_factory=list)
    positions: list = field(default_factory=list)
    tags: list = field(default_factory=list)
    departments: list = field(default_factory=list)
    colleges: list = field(default_factory=list)


@dataclass
class ScrapeResult:
    opportunities: list = field(default_factory=list)
    professors: list = field(default_factory=list)
    warnings: list = field(default_factory=list)

    def to_json(self):
        def row(obj):
            data = asdict(obj)
            if data.get("created_at") is not None:
                data["created_at"] = data["created_at"].isoformat()
            return data
        return {
            "opportunities": [row(o) for o in self.opportunities],
            "professors": [row(p) for p in self.professors],
            "warnings": list(self.warnings),
        }
