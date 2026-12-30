"""Professors from the HCII faculty directory: the list page, then each person's own page.

- `source` is the directory and `source_key` is the person's page, so a rerun updates the same row.
- Only the "Faculty" page is read, not the adjunct, affiliated, staff or student pages. It includes
  emeritus faculty and a few research scientists and center directors.
- Emails are kept as printed. Many are @cmu.edu aliases, which only match that exact address.
- Many of these people are also in Scholars. The writer keeps the profile already in the database
  and reports the ones it didn't add; see `_already_listed` in core/db.py.
"""
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from core import http
from core.models import Professor, ScrapeResult
from core.normalize import clean, find_email

SOURCE = "https://www.hcii.cmu.edu/people/faculty"
DEPARTMENT = "Human-Computer Interaction Institute"
COLLEGE = "School of Computer Science"


def _text(node):
    """The node's text on one line."""
    return " ".join(clean(node.get_text()).split()) if node else ""


def _paragraphs(node):
    """The node's text as one line per block. Bios use <p>, <div>, <li> or bare text."""
    if not node:
        return []
    for block in node.find_all(["p", "div", "li", "br"]):
        block.insert_before("\0")
        block.insert_after("\0")
    return [line for line in (" ".join(clean(part).split()) for part in node.get_text().split("\0")) if line]


def parse_directory(html):
    """One dict per person on the list page: url, name, title and email (None if not shown)."""
    people = []
    for card in BeautifulSoup(html, "html.parser").select(".person-teaser"):
        link = card.select_one("h2 a[href]")
        if not link:
            continue
        mail = card.select_one('a[href^="mailto:"]')
        people.append({
            "url": urljoin(SOURCE, link["href"]),
            "name": _text(link),
            "title": _text(card.select_one(".faculty-content-heading-position")),
            "email": find_email(mail["href"]) if mail else None,
        })
    return people


def parse_professor(person, html):
    page = BeautifulSoup(html, "html.parser")
    # .person-main also holds news and projects, so take only these two blocks
    paragraphs = _paragraphs(page.select_one(".person-main .person-bio"))
    interests = " ".join(_text(p) for p in page.select(".person-main .research-interests p")).strip()
    if interests:
        paragraphs.append(f"Research interests: {interests}")
    bio = "\n\n".join(paragraphs)
    return Professor(
        name=person["name"],
        source=SOURCE,
        source_key=person["url"],
        email=person["email"],
        bio={"htmlStripped": bio} if bio else {},  # the key Scholars uses for plain text
        positions=[{
            "position": person["title"],
            "institution": {"organisation": "Carnegie Mellon University"},
        }] if person["title"] else [],
        tags=list(dict.fromkeys(filter(None, (_text(a) for a in page.select(".research-areas a"))))),
        departments=[DEPARTMENT],
        colleges=[COLLEGE],
    )


def scrape(session=None, input_path=None, limit=None):
    if input_path:
        raise ValueError("hcii_faculty reads the live site; it takes no --input file")
    s = session or http.session()
    people = parse_directory(http.get(s, SOURCE).text)
    if not people:
        raise ValueError(f"Found nobody on {SOURCE}; the page layout has probably changed")
    result = ScrapeResult()
    for person in people[:limit]:
        try:
            html = http.get(s, person["url"]).text
        except Exception as error:  # one bad page shouldn't stop the run
            result.warnings.append(f"Skipped {person['name']}: {error}")
            continue
        if not person["email"]:
            result.warnings.append(f"No email shown for {person['name']}")
        result.professors.append(parse_professor(person, html))
    return result
