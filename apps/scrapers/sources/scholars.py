"""Professors from CMU Scholars (scholars.cmu.edu), through the JSON API its search page uses."""
from urllib.parse import quote

from core import http
from core.models import Professor, ScrapeResult
from core.normalize import clean

SOURCE = "https://scholars.cmu.edu"
USERS_URL = f"{SOURCE}/api/users"
GROUPS_URL = f"{SOURCE}/api/groups"
PER_PAGE = 25
MAX_START = 20000  # stops a runaway loop if the API ignores pagination

COLLEGES = {
    "School of Computer Science",
    "College of Engineering",
    "College of Fine Arts",
    "Dietrich College of Humanities and Social Sciences",
    "Mellon College of Science",
    "Heinz College of Information Systems and Public Policy",
    "Tepper School of Business",
    "Carnegie Mellon University Qatar",
}
# Scholars groups that belong to a college under another name
GROUP_ALIASES = {"Software Engineering Institute": "School of Computer Science"}

# Department names the catalog has under another name
DEPARTMENT_ALIASES = {"Statistics": "Statistics and Data Science Department"}

HEADERS = {
    "Accept": "application/json",
    "Origin": SOURCE,
    "Referer": f"{SOURCE}/search?by=text&type=user",
}
_FILTERS = ["customFilterOne", "tags", "customFilterTwo", "customFilterThree", "department"]


def groups_payload():
    return {"params": {"by": "text", "category": "group"}, "filters": []}


def users_payload(start):
    return {
        "params": {"by": "text", "category": "user", "text": ""},
        "pagination": {"startFrom": start, "perPage": PER_PAGE},
        "sort": "lastNameAsc",
        "filters": [
            {"name": name, "matchDocsWithMissingValues": True, "useValuesToFilter": False}
            for name in _FILTERS
        ],
    }


def college_by_group(groups_json):
    """Map group discoveryId -> college name, for groups that are colleges."""
    mapping = {}
    for group in groups_json.get("resource", []):
        name = GROUP_ALIASES.get(group.get("name"), group.get("name"))
        if name in COLLEGES:
            mapping[str(group.get("discoveryId"))] = name
    return mapping


def _text_items(items, *keys):
    out = []
    for item in items or []:
        if isinstance(item, str):
            value = item
        elif isinstance(item, dict):
            value = next((item[k] for k in keys if isinstance(item.get(k), str)), None)
        else:
            value = None
        value = clean(value)
        if value and value not in out:
            out.append(value)
    return out


def parse_professor(summary, detail, colleges_by_group):
    discovery_id = str(summary.get("discoveryId") or detail.get("discoveryId") or "")
    name = clean(f"{summary.get('firstName', '')} {summary.get('lastName', '')}")
    if not discovery_id or not name:
        return None

    positions = detail.get("positions") or []
    department = clean(positions[0].get("department")) if positions and isinstance(positions[0], dict) else ""
    department = DEPARTMENT_ALIASES.get(department, department)
    colleges = []
    for group_id in detail.get("explicitGroupMemberships") or []:
        college = colleges_by_group.get(str(group_id))
        if college and college not in colleges:
            colleges.append(college)

    bio = detail.get("tabSummaryAbout") or {}
    if isinstance(bio, str):
        bio = {"value": bio}
    tags = (detail.get("tags") or {}).get("implicit") if isinstance(detail.get("tags"), dict) else detail.get("tags")

    email = (detail.get("emailAddress") or {}).get("address")
    return Professor(
        name=name,
        source=SOURCE,
        source_key=discovery_id,
        email=clean(email).lower() or None,
        bio=bio if isinstance(bio, dict) else {},
        media=_text_items(detail.get("embeddableMediaList"), "externalLink", "embedLink"),
        positions=list(detail.get("academicAppointments") or []),
        tags=_text_items(tags, "value", "label", "name", "text"),
        departments=[department] if department else [],
        colleges=colleges,
    )


def scrape(session=None, input_path=None, limit=None):
    if input_path:
        raise ValueError("scholars reads the live API; it takes no --input file")
    s = session or http.session()
    s.headers.update(HEADERS)
    result = ScrapeResult()
    colleges = college_by_group(http.post_json(s, GROUPS_URL, groups_payload()))

    start = 0
    while start <= MAX_START:
        users = http.post_json(s, USERS_URL, users_payload(start)).get("resource", [])
        for summary in users:
            discovery_id = summary.get("discoveryId")
            try:
                detail = http.get(s, f"{USERS_URL}/{discovery_id}", headers={
                    "Referer": f"{SOURCE}/{discovery_id}-{quote(summary.get('firstName', ''))}"
                               f"-{quote(summary.get('lastName', ''))}",
                }).json()
            except Exception as error:  # one bad profile shouldn't stop the run
                result.warnings.append(f"Skipped Scholars user {discovery_id}: {error}")
                continue
            professor = parse_professor(summary, detail, colleges)
            if professor is None:
                result.warnings.append(f"Skipped Scholars user {discovery_id}: no id or name")
                continue
            result.professors.append(professor)
            if limit and len(result.professors) >= limit:
                return result
        if len(users) < PER_PAGE:
            break
        start += PER_PAGE
    return result
