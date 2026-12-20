"""SCS undergraduate research opportunities.

The page needs a CMU login, so this reads a CSV export of it instead of fetching it.
The default file is `sources/data/scs_undergrad_opportunities.csv`; pass another with --input.
"""
import csv
import re
from pathlib import Path

from core.models import Contact, Opportunity, ScrapeResult
from core.normalize import clean, find_email, find_urls, or_none, parse_local_datetime, split_list

SOURCE = "https://www.cs.cmu.edu/research/undergraduate-research-opportunities/"
DEFAULT_CSV = Path(__file__).resolve().parent / "data" / "scs_undergrad_opportunities.csv"

SCS = "School of Computer Science"
# Department column value -> (department name, college name)
DEPARTMENTS = {
    "CBD": ("Ray and Stephanie Lane Computational Biology Department", SCS),
    "CSD": ("Computer Science Department", SCS),
    "HCII": ("Human-Computer Interaction Institute", SCS),
    "LTI": ("Language Technologies Institute", SCS),
    "MLD": ("Machine Learning Department", SCS),
    "RI": ("Robotics Institute", SCS),
    "S3D": ("Software and Societal Systems Department", SCS),
    "Mechanical Engineering": ("Mechanical Engineering", "College of Engineering"),
}

# Labels inside the unnamed details column, in page order
LABELS = {
    "contact": "Project Contact:",
    "description": "Project Description:",
    "prereqs": "Prerequisite Knowledge:",
    "papers": "Link(s) to Relevant Papers:",
    "urls": "Project URLs:",
}


def split_details(text):
    """Cut the details blob into its labelled sections; missing labels give empty strings."""
    found = sorted(
        (text.find(label), key, label) for key, label in LABELS.items() if label in text
    )
    sections = {key: "" for key in LABELS}
    for i, (start, key, label) in enumerate(found):
        end = found[i + 1][0] if i + 1 < len(found) else len(text)
        sections[key] = clean(text[start + len(label):end])
    return sections


def parse_contact(text):
    """'Name - email' -> Contact; tolerates a missing name or dash."""
    email = find_email(text)
    name = clean(re.sub(r"[\w.+-]+@[\w.-]+", "", text)).strip(" -–,")
    if not name and not email:
        return None
    return Contact(name=name or email.split("@", 1)[0], email=email)


def source_key(title, contact):
    """The export has no row id: use contact email plus title."""
    who = (contact.email if contact and contact.email else "").lower()
    return f"{who}|{clean(title).lower()}"


def parse_rows(rows):
    result = ScrapeResult()
    closed = 0
    for index, row in enumerate(rows):
        title = clean(row.get("Project Title"))
        if not title:
            result.warnings.append(f"Skipped CSV row {index + 2}: no project title")
            continue
        details = split_details(row.get("") or "")
        contact = parse_contact(details["contact"])
        dept_value = clean(row.get("Department"))
        department, college = DEPARTMENTS.get(dept_value, (dept_value, SCS))
        if dept_value and dept_value not in DEPARTMENTS:
            result.warnings.append(f"Unknown department {dept_value!r} on {title!r}; assumed {SCS}")
        if clean(row.get("Accepting Applications?")).lower() == "no":
            closed += 1

        result.opportunities.append(Opportunity(
            project_title=title,
            source=SOURCE,
            source_key=source_key(title, contact),
            source_url=SOURCE,
            description=details["description"],
            prereqs=[details["prereqs"]] if details["prereqs"] else [],
            relevant_links=find_urls(details["papers"] + "\n" + details["urls"]),
            time_commitment=or_none(row.get("Time Commitment (Hours/Week)")),
            keywords=split_list(row.get("Keywords")),
            created_at=parse_local_datetime(row.get("Date Added"), ("%m-%d-%Y", "%m/%d/%Y")),
            contacts=[contact] if contact else [],
            departments=[department] if department else [],
            colleges=[college],
        ))
    if closed:
        result.warnings.append(f"{closed} listings say they aren't accepting applications and are still included")
    return result


def scrape(session=None, input_path=None):
    path = Path(input_path) if input_path else DEFAULT_CSV
    with path.open(encoding="utf-8", newline="") as f:
        return parse_rows(list(csv.DictReader(f)))
