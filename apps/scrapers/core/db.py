"""Write a ScrapeResult to PostgreSQL in one transaction.

- Rows are upserted on UNIQUE (source, source_key): a rerun updates the row it wrote
  last time instead of adding a duplicate.
- Departments and colleges are looked up by name in the catalog tables, which a
  migration fills. Names with no catalog row are reported, not created.
- Contacts become the listing's owners (opportunity_owners -> professors), which lets
  them edit it in the app. A contact with no professor row is reported and left out,
  and a listing whose contacts all have none is skipped. Writers never create a
  professor from a contact, so run the professor sources first.
- A professor source takes over an 'app' row (made by the API when someone posts a
  listing) for the same person instead of adding a second one.
- Someone another professor source already added is reported and left as they are, so
  each person keeps one profile. Here a matching name is enough, unlike for contacts:
  a wrong match only leaves a profile out, while a wrong owner could edit a listing.
- Links are only added, never removed.

Writers never create or alter tables; schema changes go in apps/api/db/migrations/.
"""
import uuid
from collections import Counter
from dataclasses import dataclass, field

from core.normalize import name_key, same_person_emails

# Fixed namespace so the same (table, source, source_key) always gives the same id.
ID_NAMESPACE = uuid.UUID("6f1c2a52-4d0e-4f7b-9a43-3c1d8e2b7a90")


def make_id(table, source, source_key):
    return str(uuid.uuid5(ID_NAMESPACE, f"{table}\x1f{source}\x1f{source_key}"))


def validate(result):
    """Problems that would make a write wrong. An empty list means it is safe to write."""
    problems = []
    for kind, rows, title_attr in (
        ("opportunity", result.opportunities, "project_title"),
        ("professor", result.professors, "name"),
    ):
        keys = Counter((r.source, r.source_key) for r in rows)
        for (source, key), count in keys.items():
            if count > 1:
                problems.append(f"{count} {kind} rows share source_key {key!r} from {source}")
        for r in rows:
            if not r.source or not r.source_key:
                problems.append(f"{kind} {getattr(r, title_attr)!r} has no source or source_key")
            if not getattr(r, title_attr):
                problems.append(f"{kind} with source_key {r.source_key!r} has no {title_attr}")
    for o in result.opportunities:
        if o.pay_type not in ("paid", "unpaid", "credit", "unknown"):
            problems.append(f"opportunity {o.source_key!r} has pay_type {o.pay_type!r}")
    return problems


@dataclass
class WriteReport:
    inserted: Counter = field(default_factory=Counter)
    updated: Counter = field(default_factory=Counter)
    links: Counter = field(default_factory=Counter)
    unknown_departments: set = field(default_factory=set)
    unknown_colleges: set = field(default_factory=set)
    # (listing title, [contacts with no professor row])
    skipped_opportunities: list = field(default_factory=list)  # no known contact: not written
    left_out_contacts: list = field(default_factory=list)      # written with its known contacts only
    # (scraped name, scraped email, email in the database): another source has them, not written
    already_listed: list = field(default_factory=list)


def connect(url):
    import psycopg  # imported here so dry runs and tests never need a database
    return psycopg.connect(url, autocommit=True)


def write(conn, result):
    problems = validate(result)
    if problems:
        raise ValueError("Refusing to write:\n" + "\n".join(problems))
    report = WriteReport()
    with conn.transaction():
        with conn.cursor() as cur:
            writer = _Writer(cur, report)
            for professor in result.professors:
                writer.professor(professor)
            for opportunity in result.opportunities:
                writer.opportunity(opportunity)
    return report


OPPORTUNITY_SQL = """
INSERT INTO research_opportunities (
  id, project_title, description, desired_skill_level, pay_type, position,
  prereqs, relevant_links, source, source_key, source_url, time_commitment,
  anticipated_end_date, keywords, created_at
) VALUES (
  %(id)s, %(project_title)s, %(description)s, %(desired_skill_level)s, %(pay_type)s, %(position)s,
  %(prereqs)s::text[], %(relevant_links)s::text[], %(source)s, %(source_key)s, %(source_url)s,
  %(time_commitment)s, %(anticipated_end_date)s, %(keywords)s::text[],
  COALESCE(%(created_at)s::timestamptz, now())
)
ON CONFLICT (source, source_key) DO UPDATE SET
  project_title        = EXCLUDED.project_title,
  description          = EXCLUDED.description,
  desired_skill_level  = EXCLUDED.desired_skill_level,
  pay_type             = EXCLUDED.pay_type,
  position             = EXCLUDED.position,
  prereqs              = EXCLUDED.prereqs,
  relevant_links       = EXCLUDED.relevant_links,
  source_url           = EXCLUDED.source_url,
  time_commitment      = EXCLUDED.time_commitment,
  anticipated_end_date = EXCLUDED.anticipated_end_date,
  keywords             = EXCLUDED.keywords,
  created_at           = COALESCE(%(created_at)s::timestamptz, research_opportunities.created_at),
  updated_at           = now()
RETURNING id, (xmax = 0) AS inserted
"""

PROFESSOR_SQL = """
INSERT INTO professors (id, name, email, bio, media, positions, tags, source, source_key)
VALUES (%(id)s, %(name)s, %(email)s, %(bio)s, %(media)s::text[], %(positions)s, %(tags)s::text[],
        %(source)s, %(source_key)s)
ON CONFLICT (source, source_key) DO UPDATE SET
  name       = EXCLUDED.name,
  email      = EXCLUDED.email,
  bio        = EXCLUDED.bio,
  media      = EXCLUDED.media,
  positions  = EXCLUDED.positions,
  tags       = EXCLUDED.tags,
  updated_at = now()
RETURNING id, (xmax = 0) AS inserted
"""


# Hand an 'app' row to a professor source, so the upsert that follows updates it.
ADOPT_SQL = """
UPDATE professors SET source = %(source)s, source_key = %(source_key)s
WHERE id = %(id)s AND source = 'app' AND NOT EXISTS (
  SELECT 1 FROM professors WHERE source = %(source)s AND source_key = %(source_key)s
)
"""


class _Writer:
    def __init__(self, cur, report):
        self.cur = cur
        self.report = report
        self._catalog = {}
        self._professor_by_email = {}
        self._stored_professors = None

    def _lookup(self, table, name):
        """Catalog id for a name. "Physics" also finds "Physics Department", and "Drama" "School of Drama"."""
        key = (table, name.strip().lower())
        if key not in self._catalog:
            names = [key[1]]
            if table == "departments":
                names += [f"{key[1]} department", f"school of {key[1]}"]
            self._catalog[key] = None
            for candidate in names:
                self.cur.execute(f"SELECT id FROM {table} WHERE lower(btrim(name)) = %s", (candidate,))
                row = self.cur.fetchone()
                if row:
                    self._catalog[key] = row[0]
                    break
        return self._catalog[key]

    def _link_catalog(self, link_table, owner_column, owner_id, table, names, unknown):
        target_column = "department_id" if table == "departments" else "college_id"
        for name in names:
            target_id = self._lookup(table, name)
            if target_id is None:
                unknown.add(name)
                continue
            self.cur.execute(
                f"INSERT INTO {link_table} ({owner_column}, {target_column}) VALUES (%s, %s) "
                "ON CONFLICT DO NOTHING",
                (owner_id, target_id),
            )
            self.report.links[link_table] += 1

    def _upsert(self, sql, params, kind):
        self.cur.execute(sql, params)
        row_id, inserted = self.cur.fetchone()
        (self.report.inserted if inserted else self.report.updated)[kind] += 1
        return row_id

    def _already_listed(self, p):
        """The (source, source_key, name, email) another professor source has for this person, if any."""
        if self._stored_professors is None:
            self.cur.execute(
                "SELECT source, source_key, name, email FROM professors "
                "WHERE source IS NOT NULL AND source <> 'app'"
            )
            self._stored_professors = self.cur.fetchall()
        if any((s, key) == (p.source, p.source_key) for s, key, _, _ in self._stored_professors):
            return None  # this source's own row: a rerun updates it
        others = [row for row in self._stored_professors if row[0] != p.source]
        emails = same_person_emails(p.email) if p.email else []
        by_email = next((row for row in others if (row[3] or "").lower() in emails), None)
        return by_email or next((row for row in others if name_key(row[2]) == name_key(p.name)), None)

    def professor(self, p):
        from psycopg.types.json import Jsonb
        listed = self._already_listed(p)
        if listed:
            self.report.already_listed.append((p.name, p.email, listed[3]))
            return
        existing_id = self._find_professor(p.email) if p.email else None
        if existing_id:
            self.cur.execute(ADOPT_SQL, {"id": existing_id, "source": p.source, "source_key": p.source_key})
        row_id = self._upsert(PROFESSOR_SQL, {
            "id": make_id("professors", p.source, p.source_key),
            "name": p.name,
            "email": p.email,
            "bio": Jsonb(p.bio or {}),
            "media": list(p.media),
            "positions": Jsonb(list(p.positions)),
            "tags": list(p.tags),
            "source": p.source,
            "source_key": p.source_key,
        }, "professors")
        if p.email:
            self._professor_by_email[p.email.lower()] = row_id
        self._link_catalog("professor_departments", "professor_id", row_id,
                           "departments", p.departments, self.report.unknown_departments)
        self._link_catalog("professor_colleges", "professor_id", row_id,
                           "colleges", p.colleges, self.report.unknown_colleges)

    def _find_professor(self, email):
        email = email.lower()
        if email in self._professor_by_email:
            return self._professor_by_email[email]
        row = None
        # This exact address first, then the same Andrew ID at the other domain
        for address in sorted(same_person_emails(email), key=lambda a: a != email):
            self.cur.execute(
                "SELECT id FROM professors WHERE lower(email) = %s "
                "ORDER BY user_id IS NOT NULL DESC, created_at LIMIT 1", (address,)
            )
            row = self.cur.fetchone()
            if row:
                break
        self._professor_by_email[email] = row[0] if row else None
        return self._professor_by_email[email]

    def opportunity(self, o):
        owners = [(c, self._find_professor(c.email) if c.email else None) for c in o.contacts]
        unknown = [c.email or c.name for c, professor_id in owners if professor_id is None]
        if unknown and len(unknown) == len(owners):
            self.report.skipped_opportunities.append((o.project_title, unknown))
            return
        if unknown:
            self.report.left_out_contacts.append((o.project_title, unknown))
        row_id = self._upsert(OPPORTUNITY_SQL, {
            "id": make_id("research_opportunities", o.source, o.source_key),
            "project_title": o.project_title,
            "description": o.description or "",
            "desired_skill_level": o.desired_skill_level,
            "pay_type": o.pay_type,
            "position": o.position,
            "prereqs": list(o.prereqs),
            "relevant_links": list(o.relevant_links),
            "source": o.source,
            "source_key": o.source_key,
            "source_url": o.source_url,
            "time_commitment": o.time_commitment,
            "anticipated_end_date": o.anticipated_end_date,
            "keywords": list(o.keywords),
            "created_at": o.created_at,
        }, "research_opportunities")
        self._link_catalog("opportunity_departments", "opportunity_id", row_id,
                           "departments", o.departments, self.report.unknown_departments)
        self._link_catalog("opportunity_colleges", "opportunity_id", row_id,
                           "colleges", o.colleges, self.report.unknown_colleges)
        for _, professor_id in owners:
            if professor_id is None:
                continue
            # clock_timestamp(), like the API: owners are shown in the order they were added.
            self.cur.execute(
                "INSERT INTO opportunity_owners (opportunity_id, professor_id, created_at) "
                "VALUES (%s, %s, clock_timestamp()) ON CONFLICT DO NOTHING",
                (row_id, professor_id),
            )
            self.report.links["opportunity_owners"] += 1
