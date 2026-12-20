"""Every source `run.py` can run, by name.

A source module exposes `scrape(session=None, input_path=None, ...)` returning a
`core.models.ScrapeResult`. It must not touch the database.
"""
from sources import hcii, scholars, scs

SOURCES = {
    "hcii": hcii,
    "scs": scs,
    "scholars": scholars,
}
