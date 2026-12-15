"""Shared helpers: database, time handling, parsing and the DGEG HTTP client."""
import json
import math
import os
import re
import sqlite3
import time
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

LISBON = ZoneInfo("Europe/Lisbon")
UTC = timezone.utc
ISO = "%Y-%m-%dT%H:%M:%SZ"
DEFAULT_DB = Path(__file__).resolve().parent.parent / "atestar.db"

BASE_URL = "https://precoscombustiveis.dgeg.gov.pt/api/PrecoComb"
USER_AGENT = os.environ.get(
    "ATESTAR_USER_AGENT",
    "Atestar/0.1 (public fuel-price tool; +https://github.com/carlossilva1995pt-lang/atestar)",
)


# --- database -------------------------------------------------------------

def connect(path):
    """Open the database, creating the schema if needed.

    Autocommit mode: callers open transactions explicitly with BEGIN.
    """
    conn = sqlite3.connect(str(path), timeout=60, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")  # the portal can read during writes
    conn.execute("PRAGMA foreign_keys=ON")
    conn.executescript((Path(__file__).parent / "schema.sql").read_text("utf-8"))
    return conn


# --- time -----------------------------------------------------------------

def to_iso(dt):
    return dt.astimezone(UTC).strftime(ISO)


def from_iso(text):
    return datetime.strptime(text, ISO).replace(tzinfo=UTC)


def utc_now():
    return datetime.now(UTC).replace(microsecond=0)


def lisbon_today(now=None):
    return (now or utc_now()).astimezone(LISBON).date()


def day_bounds(day: date):
    """UTC start and end of a Lisbon calendar day.

    Converted to UTC *before* any subtraction: Python subtracts datetimes that
    share a tzinfo by wall clock, which makes 23 h and 25 h days look like 24 h.
    """
    def midnight(d):
        return datetime(d.year, d.month, d.day, tzinfo=LISBON).astimezone(UTC)
    return midnight(day), midnight(day + timedelta(days=1))


def parse_dgeg_time(text):
    """DGEG's '2026-12-14 15:40' (Lisbon local time) -> UTC ISO text, or None."""
    if not isinstance(text, str):
        return None
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
        try:
            return to_iso(datetime.strptime(text.strip(), fmt).replace(tzinfo=LISBON))
        except ValueError:
            continue
    return None


# --- values ---------------------------------------------------------------

_PRICE = re.compile(r"(\d+(?:[.,]\d+)?)\s*(?:€.*)?")


def parse_price(value):
    """'1,589 €', '1,589 €/litro', '1.589' or a number -> float, else None."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        price = float(value)
    else:
        match = _PRICE.fullmatch(str(value).strip())
        if not match:
            return None
        price = float(match.group(1).replace(",", "."))
    return price if math.isfinite(price) and 0 < price < 10 else None


def clean(value):
    """Trim text and collapse inner whitespace; blank -> None."""
    if value is None:
        return None
    return " ".join(str(value).split()) or None


# --- DGEG client ----------------------------------------------------------

class DgegError(Exception):
    pass


class DgegClient:
    """Sequential client: at least `delay` s between requests, 3 tries each."""

    def __init__(self, delay=1.0, tries=3, timeout=60):
        self.delay, self.tries, self.timeout = delay, tries, timeout
        self._last = None

    def get(self, endpoint, **params):
        url = f"{BASE_URL}/{endpoint}"
        if params:
            url += "?" + urllib.parse.urlencode(params)
        error = None
        for attempt in range(self.tries):
            if attempt:
                time.sleep(2 ** attempt)
            if self._last is not None:
                time.sleep(max(0.0, self.delay - (time.monotonic() - self._last)))
            try:
                return self._fetch(url)
            except (OSError, ValueError, DgegError) as exc:
                error = exc
            finally:
                self._last = time.monotonic()
        raise DgegError(f"{endpoint} {params}: {error}")

    def _fetch(self, url):
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(request, timeout=self.timeout) as response:
            body = json.loads(response.read().decode("utf-8"))
        if not isinstance(body, dict) or not body.get("status"):
            raise DgegError(f"unexpected response: {str(body)[:200]}")
        return body.get("resultado")
