"""Small text helpers shared by scrapers."""
import re
import unicodedata
from datetime import datetime
from zoneinfo import ZoneInfo

CAMPUS_TZ = ZoneInfo("America/New_York")
URL_RE = re.compile(r"https?://[^\s,;<>\"']+")
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


def clean(value):
    """Collapse runs of spaces and tabs, strip, and turn non-breaking spaces into spaces."""
    if value is None:
        return ""
    text = str(value).replace("\xa0", " ")
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.splitlines()]
    return "\n".join(lines).strip()


def or_none(value):
    text = clean(value)
    return text or None


def split_list(value, sep=","):
    return [part for part in (clean(p) for p in clean(value).split(sep)) if part]


def find_urls(value):
    seen = []
    for url in URL_RE.findall(value or ""):
        url = url.rstrip(".)")
        if url not in seen:
            seen.append(url)
    return seen


def find_email(value):
    match = EMAIL_RE.search(value or "")
    return match.group(0).lower() if match else None


def pay_type(text):
    """Map free text such as "Independent Study, Paid" to paid, unpaid, credit or unknown.

    Paid wins over credit when a listing offers both.
    """
    lowered = clean(text).lower()
    parts = [p.strip() for p in lowered.split(",")]
    if "paid" in parts or "stipend" in lowered or "sura" in lowered:
        return "paid"
    if "independent study" in lowered or "credit" in lowered:
        return "credit"
    if "unpaid" in lowered or "volunt" in lowered:
        return "unpaid"
    return "unknown"


def parse_local_datetime(text, formats):
    """Parse a campus-local date or time with the first matching format; None if none match."""
    text = clean(text)
    for fmt in formats:
        try:
            return datetime.strptime(text, fmt).replace(tzinfo=CAMPUS_TZ)
        except ValueError:
            continue
    return None


def name_key(name):
    """A name without case, accents or extra spaces, so "Carolyn Rosé" equals "Carolyn Rose"."""
    plain = unicodedata.normalize("NFKD", clean(name)).encode("ascii", "ignore").decode()
    return " ".join(plain.lower().split())


def same_person_emails(email):
    """The addresses known to belong to the same person as this one, itself included.

    x@andrew.cmu.edu and x@cs.cmu.edu are the same Andrew ID. x@cmu.edu is an alias its
    owner chose, so it may be someone else's Andrew ID and only ever equals itself.
    """
    email = email.lower()
    local, _, domain = email.partition("@")
    if domain in ("andrew.cmu.edu", "cs.cmu.edu"):
        return [f"{local}@andrew.cmu.edu", f"{local}@cs.cmu.edu"]
    return [email]
