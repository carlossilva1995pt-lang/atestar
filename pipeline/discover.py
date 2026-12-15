"""Find recent news articles that may forecast fuel prices, from the sites' own feeds."""
import html
import json
import re
from datetime import datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urlsplit

from articles import ascii_url
from common import LISBON, clean

SOURCES = Path(__file__).resolve().parent / "sources.json"

_ITEM = re.compile(r"(?is)<(item|entry|url)\b[^>]*>(.*?)</\1>")
_FUEL = re.compile(r"(?i)combust|gas[oó]leo|gasolina|diesel|\bGPL\b|bombas?\b|dep[oó]sito\b|abastec")
_CHANGE = re.compile(r"(?i)semana|segunda|amanh[aã]|s[oó]be|subi|desc[ei]|descid|baix|aument|alivi|al[ií]vio"
                     r"|agrav|c[eê]ntimo|pre[cç]o|\bISP\b|mais (?:car|barat)|pagar|mexe|mud|dispar"
                     r"|recorde|escal|queda|cai|trava|recu")


def load_sources(path=SOURCES):
    return json.loads(Path(path).read_text("utf-8"))["sources"]


def looks_relevant(title):
    """Cheap filter on the headline, so only likely articles are opened."""
    return bool(_FUEL.search(title) and _CHANGE.search(title))


def _tag(block, *names):
    for name in names:
        match = re.search(rf"(?is)<{name}\b[^>]*>(.*?)</{name}>", block)
        if match:
            text = re.sub(r"(?s)<!\[CDATA\[(.*?)\]\]>", r"\1", match.group(1))
            return clean(html.unescape(html.unescape(text)))
    return None


def _when(text):
    if not text:
        return None
    try:
        when = datetime.fromisoformat(re.sub(r"\.\d+", "", text).replace("Z", "+00:00"))
    except ValueError:
        try:
            when = parsedate_to_datetime(text)
        except (TypeError, ValueError):
            return None
    return when if when.tzinfo else when.replace(tzinfo=LISBON)


def parse_feed(text):
    """RSS, Atom or news sitemap -> [{"url", "title", "published"}], skipping broken items."""
    found = []
    for _, block in _ITEM.findall(text):
        link = _tag(block, "loc", "link")
        if not link:
            match = re.search(r"""<link\b[^>]*href=["']([^"']+)""", block)
            link = match and html.unescape(match.group(1))
        title = _tag(block, "news:title", "title")
        published = _when(_tag(block, "news:publication_date", "pubDate", "published", "updated"))
        if link and title and published:
            found.append({"url": ascii_url(link), "title": title, "published": published})
    return found


def discover(reader, since, until, sources=None):
    """-> (articles, problems). Articles published in the period with a likely headline."""
    found, problems = {}, []
    for source in sources if sources is not None else load_sources():
        for feed in source["feeds"]:
            if not reader.allowed(feed):
                problems.append(f"{source['publisher']}: robots.txt does not allow the feed")
                continue
            try:
                items = parse_feed(reader.fetch(feed))
            except OSError as error:
                problems.append(f"{source['publisher']}: feed not available ({error})")
                continue
            if not items:
                problems.append(f"{source['publisher']}: the feed was empty or has changed")
            for item in items:
                if (since <= item["published"] <= until and looks_relevant(item["title"])
                        and urlsplit(item["url"]).netloc in source["hosts"]):
                    found.setdefault(item["url"], {**item, "publisher": source["publisher"]})
    return sorted(found.values(), key=lambda i: i["published"]), problems
