"""Find the PostgreSQL connection string.

`DATABASE_URL` comes from the environment if it is set, otherwise from
`apps/api/config.env`, the same file the API and `npm run db:migrate` use.
Never print the value: it contains the database password.
"""
import os
import re
from pathlib import Path

SCRAPERS_DIR = Path(__file__).resolve().parents[1]
API_CONFIG = SCRAPERS_DIR.parent / "api" / "config.env"


class ConfigError(RuntimeError):
    pass


def read_env_file(path):
    """Parse KEY=VALUE lines; ignores blanks, comments and an `export ` prefix."""
    values = {}
    for raw in Path(path).read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export "):]
        key, _, value = line.partition("=")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        values[key.strip()] = value
    return values


def _for_psycopg(url):
    """`sslmode=no-verify` exists only in Node's pg. libpq calls the same thing (encrypted,
    certificate not checked) `require`."""
    return re.sub(r"([?&]sslmode=)no-verify(?=&|$)", r"\1require", url)


def database_url(config_path=API_CONFIG):
    url = os.environ.get("DATABASE_URL", "").strip()
    if url:
        return _for_psycopg(url)
    path = Path(config_path)
    if path.is_file():
        url = read_env_file(path).get("DATABASE_URL", "").strip()
        if url:
            return _for_psycopg(url)
    raise ConfigError(
        f"DATABASE_URL is not set in the environment or in {path}. "
        "See apps/api/db/README.md."
    )
