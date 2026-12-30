"""HCII project listings, read live from the HCII Google Form response sheet.

The sheet must stay readable by anyone with the link; its CSV export is fetched each run.

Decisions behind this scraper (December 2026). The matching itself is in core/db.py.

Contacts and owners
- A listing's contacts become its owners, who can edit and delete it in the app. So we
  would rather leave someone out than pair a name with the wrong address.
- Contacts are matched to `professors` by email, never by their name.
- x@andrew.cmu.edu and x@cs.cmu.edu count as the same person, because both use the Andrew ID.
  On the other hand, x@andrew.cmu.edu and x@cmu.edu do not, since x@cmu.edu is an alias its owner chose. 
  A professor listed here by alias and in Scholars by Andrew ID is therefore not matched.
- Within this sheet, the same full name with two addresses is taken as one person, and their
  @andrew.cmu.edu address is used. See People.
- A listing is written if at least one contact is in `professors`. The other contacts are left
  off, and a listing with no known contact is skipped. Many contacts here are postdocs and PhD
  students, and whether they can own listings is undecided.
- Because of that, write `scholars` (or another professor source) before this one. This source relies
  on existing professors to exist.

Rows
- `source` is the sheet and `source_key` is the form timestamp plus the submitter's email, so
  a rerun updates the same listing even after the sheet is sorted. See source_key().
- `created_at` is the form timestamp, not the time of the scrape.
- Listings are cleared and scraped again every semester. Professors are kept.
- Closed listings are still included and counted in a warning. What to do with them is undecided.
"""
import csv
import io
import re

from core import http
from core.models import Contact, Opportunity, ScrapeResult
from core.normalize import EMAIL_RE, clean, find_email, or_none, parse_local_datetime, pay_type, same_person_emails

SHEET_ID = "1AtmjGPa0gTOezwukgJiRWcvzQXZYL1lueRqrE5ayWcQ"
GID = "1632610366"
SOURCE = f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/edit?gid={GID}"
EXPORT_URL = f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/export?format=csv&gid={GID}"

DEPARTMENT = "Human-Computer Interaction Institute"
COLLEGE = "School of Computer Science"
TIMESTAMP_FORMATS = ("%m/%d/%Y %H:%M:%S", "%m/%d/%Y %H:%M", "%m/%d/%Y")


def source_key(row, sheet_row):
    """Form timestamp plus submitter email: stays put when sheet rows are sorted or inserted.

    Falls back to the sheet row number when the timestamp is blank.
    """
    submitted = parse_local_datetime(row.get("Timestamp"), TIMESTAMP_FORMATS)
    if submitted is None:
        return f"row:{sheet_row}"
    submitter = (clean(row.get("Email Address")) or "").lower()
    return f"{submitted.isoformat()}|{submitter}"


def _local_part(email):
    return email.split("@", 1)[0]


def _person_key(email):
    """The same value for every address known to be one person's."""
    return same_person_emails(email)[0]


def _fix_email(email):
    """Lowercase, and complete the 'cmu.ed' typo."""
    return re.sub(r"@((?:\w+\.)?cmu)\.ed$", r"@\1.edu", email.lower())


def _looks_like(name, email):
    """Whether an address contains the start of one of the person's names (nmartela, Nik Martelaro)."""
    local = _local_part(email)
    return any(len(part) >= 3 and part[:4] in local for part in re.findall(r"[a-z]+", name.lower()))


def split_contacts(text):
    """The addresses in an "Email Contact" cell as [(email, name or None)].

    Reads "a@cmu.edu (Ann Lee), b@cmu.edu" and "Ann Lee (a@cmu.edu); Faculty Advisor: Bo Li (b@cmu.edu)".
    """
    found = []
    for part in re.split(r"[;,\n]", clean(text)):
        match = EMAIL_RE.search(part)
        if match:
            name = re.sub(r"[()<>]", " ", part.replace(match.group(0), " ")).rsplit(":", 1)[-1]
            found.append((_fix_email(match.group(0)), clean(name) or None))
    return found


def _person_name(text):
    """One person's name: "Ann Lee (https://a.com), Bo Li" -> "Ann Lee"."""
    name = re.split(r"[,&]", re.sub(r"\(?https?://\S+", "", clean(text)))[0]
    return re.sub(r"\s+ph\.?d\.?$", "", name.strip(), flags=re.I)


class People:
    """Works out whose address is whose across the whole sheet.

    "Your Name" is often not the person in "Email Contact" (a professor lists a student, or a
    colleague fills in the form), and owners can edit a listing, so the two are paired only when
    there's a reason to: the cell names the person, the address resembles the name, or it is the
    address the form was sent from and nothing better is known for that name. Someone with two
    addresses gets one, @andrew.cmu.edu if they have it. A person never named is shown by the start of their address.
    """

    def __init__(self, rows):
        self.name_by_key = {}
        self.email_by_name = {}
        parsed = [self._read(row) for row in rows]
        for _, _, contacts in parsed:
            for email, name in contacts:
                if name:
                    self._pair(name, email)
        for name, submitter, contacts in parsed:
            for email in [e for e, _ in contacts] + ([submitter] if submitter else []):
                if name and _looks_like(name, email):
                    self._pair(name, email)
        for name, submitter, contacts in parsed:
            if name and submitter and name.lower() not in self.email_by_name:
                same = [e for e, _ in contacts if _person_key(e) == _person_key(submitter)]
                if same:
                    self._pair(name, same[0])

    @staticmethod
    def _read(row):
        name = _person_name(row.get("Your Name"))
        submitter = find_email(row.get("Email Address"))
        return name, submitter, split_contacts(row.get("Email Contact"))

    def _pair(self, name, email):
        self.name_by_key.setdefault(_person_key(email), name)
        known = self.email_by_name.get(name.lower())
        if known is None or (email.endswith("@andrew.cmu.edu") and not known.endswith("@andrew.cmu.edu")):
            self.email_by_name[name.lower()] = email

    def contacts(self, row):
        """The people in "Email Contact", then "Your Name" if they aren't among them."""
        name, _, listed = self._read(row)
        contacts = {}
        for email, _ in listed:
            person = self.name_by_key.get(_person_key(email), _local_part(email))
            email = self.email_by_name.get(person.lower(), email)
            contacts.setdefault(_person_key(email), Contact(name=person, email=email))
        if name:
            own = self.email_by_name.get(name.lower())
            contacts.setdefault(_person_key(own) if own else name, Contact(name=name, email=own))
        return list(contacts.values())


def parse(csv_text):
    result = ScrapeResult()
    closed = 0
    rows = [{(k or "").strip(): v for k, v in raw.items()} for raw in csv.DictReader(io.StringIO(csv_text))]
    people = People(rows)
    for index, row in enumerate(rows):
        sheet_row = index + 2  # row 1 is the header
        title = clean(row.get("Project Title"))
        if not title:
            result.warnings.append(f"Skipped sheet row {sheet_row}: no project title")
            continue

        contacts = people.contacts(row)
        for contact in contacts:
            if not contact.email:
                result.warnings.append(f"Sheet row {sheet_row}: no email found for {contact.name}")
        position_type = clean(row.get("Position Type:"))
        skills = clean(row.get("Desired Skills"))
        link = clean(row.get("Project URL (optional)"))
        if clean(row.get("Availability")).lower().startswith("closed"):
            closed += 1

        result.opportunities.append(Opportunity(
            project_title=title,
            source=SOURCE,
            source_key=source_key(row, sheet_row),
            source_url=SOURCE,
            description=clean(row.get("Short Description")),
            desired_skill_level=or_none(row.get("Seeking:")),
            pay_type=pay_type(position_type),
            position=or_none(row.get("Project Role")),
            prereqs=[skills] if skills else [],
            relevant_links=[link] if link else [],
            anticipated_end_date=or_none(row.get("Anticipated Project End Date")),
            created_at=parse_local_datetime(row.get("Timestamp"), TIMESTAMP_FORMATS),
            contacts=contacts,
            departments=[DEPARTMENT],
            colleges=[COLLEGE],
            keywords=[],
        ))
    if closed:
        result.warnings.append(f"{closed} listings are marked Closed/Filled and are still included")
    return result


def scrape(session=None, input_path=None):
    """Fetch the live sheet, or read a downloaded CSV when input_path is given."""
    if input_path:
        with open(input_path, encoding="utf-8", newline="") as f:
            return parse(f.read())
    response = http.get(session or http.session(), EXPORT_URL)
    response.encoding = "utf-8"
    return parse(response.text)
