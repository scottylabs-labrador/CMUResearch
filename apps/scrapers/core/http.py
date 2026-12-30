"""One requests session per run, with a timeout on every call."""
import requests

TIMEOUT = 30
USER_AGENT = "Mozilla/5.0 (compatible; CMU-Research-Scraper/1.0)"


def session():
    s = requests.Session()
    s.headers["User-Agent"] = USER_AGENT
    return s


def get(s, url, **kwargs):
    kwargs.setdefault("timeout", TIMEOUT)
    response = s.get(url, **kwargs)
    response.raise_for_status()
    return response


def post_json(s, url, payload, **kwargs):
    kwargs.setdefault("timeout", TIMEOUT)
    response = s.post(url, json=payload, **kwargs)
    response.raise_for_status()
    return response.json()
