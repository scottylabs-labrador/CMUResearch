"""HCII project listings, read live from the HCII Google Form response sheet.

The sheet must stay readable by anyone with the link; its CSV export is fetched each run.
"""
import csv
import io

from core import http
from core.models import Contact, Opportunity, ScrapeResult
from core.normalize import clean, find_email, or_none, parse_local_datetime, pay_type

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


def parse(csv_text):
    result = ScrapeResult()
    closed = 0
    reader = csv.DictReader(io.StringIO(csv_text))
    for index, raw in enumerate(reader):
        sheet_row = index + 2  # row 1 is the header
        row = {(k or "").strip(): v for k, v in raw.items()}
        title = clean(row.get("Project Title"))
        if not title:
            result.warnings.append(f"Skipped sheet row {sheet_row}: no project title")
            continue

        name = clean(row.get("Your Name"))
        email = find_email(row.get("Email Contact"))
        contacts = []
        if name or email:
            contacts.append(Contact(name=name or email.split("@", 1)[0], email=email))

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
