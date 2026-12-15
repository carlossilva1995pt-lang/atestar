"""Read news articles politely: robots.txt first, then the title, date and main text.

The text is only kept in memory, or in a git-ignored folder on this machine while
testing. It is never published or stored in the database.
"""
import hashlib
import html
import http.client
import json
import re
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from urllib.parse import quote, urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser

from common import LISBON, USER_AGENT, clean

# An AI service reads the text for us, so a site that blocks these is left alone
# even where our own User-Agent would be let in.
AI_AGENTS = ["GPTBot", "ChatGPT-User", "OAI-SearchBot", "OpenAI"]
PAUSE = 1.0
TIMEOUT = 30
MAX_BYTES = 5_000_000
MAX_TEXT = 12_000  # characters; far more than a fuel article needs


class ArticleError(Exception):
    pass


def ascii_url(url):
    """Percent-encode emoji and accents, leaving what is already encoded."""
    p = urlsplit(url)
    return urlunsplit((p.scheme, p.netloc, quote(p.path, safe="/%:@+,;=~()!*'"),
                       quote(p.query, safe="=&%+/:,;"), ""))


# --- reading the page -----------------------------------------------------

_SKIP = re.compile(r"(?is)<(script|style|noscript|nav|header|footer|aside|form|figure|iframe)\b.*?</\1>")
_ARTICLE = re.compile(r"(?is)<article\b(?:(?!<article\b).)*?</article>")
_BLOCK = re.compile(r"(?is)<(p|h2|h3|li|blockquote|td)\b[^>]*>(.*?)</\1>")


_CODE = re.compile(r"\b[\w$.]+\(\{.*?\}\);?")  # advert calls left inside the text


def _plain(fragment):
    text = html.unescape(re.sub(r"<[^>]+>", " ", fragment))
    return clean(_CODE.sub(" ", text)) or ""


def _meta(page, *names):
    for name in names:
        for tag in re.findall(r"(?is)<meta\b[^>]*>", page):
            if re.search(rf"""(?:property|name|itemprop)=["']{re.escape(name)}["']""", tag):
                value = re.search(r"""content=(?:"([^"]*)"|'([^']*)')""", tag)
                if value:
                    return clean(html.unescape(value.group(1) or value.group(2) or ""))
    return None


def _json_ld(page):
    """Every object inside the page's JSON-LD blocks."""
    found = []

    def walk(value):
        if isinstance(value, list):
            for v in value:
                walk(v)
        elif isinstance(value, dict):
            found.append(value)
            for v in value.values():
                walk(v)
    for raw in re.findall(r"(?is)<script[^>]*ld\+json[^>]*>(.*?)</script>", page):
        try:
            walk(json.loads(raw, strict=False))
        except ValueError:
            continue
    return found


def _published(page, data):
    texts = [d.get("datePublished") for d in data if isinstance(d.get("datePublished"), str)]
    texts.append(_meta(page, "article:published_time", "datePublished", "date",
                       "pubdate"))
    for text in texts:
        try:
            when = datetime.fromisoformat(re.sub(r"\.\d+", "", text.strip()).replace("Z", "+00:00"))
        except (AttributeError, ValueError):
            continue
        return when if when.tzinfo else when.replace(tzinfo=LISBON)
    return None


def parse(page):
    """HTML -> {"title", "published" (aware datetime or None), "text", "free"}."""
    data = _json_ld(page)
    free = not any(str(d.get("isAccessibleForFree", True)).lower() == "false" for d in data)
    title = _meta(page, "og:title")
    if not title:
        match = re.search(r"(?is)<h1\b[^>]*>(.*?)</h1>", page)
        title = _plain(match.group(1)) if match else None
    body = _SKIP.sub(" ", page)
    # Short <article> elements are cards for other stories: their headlines and figures
    # belong to other weeks, so they must not reach the reader.
    body = _ARTICLE.sub(lambda m: m.group(0) if len(_plain(m.group(0))) >= 600 else " ", body)
    main = max(_ARTICLE.findall(body), key=len, default=body)
    blocks = []
    for _, inner in _BLOCK.findall(main):
        text = _plain(inner)
        if len(text) >= 30 and text not in blocks:
            blocks.append(text)
    text = "\n".join(blocks)
    if len(text) < 600:  # RTP writes its text straight into a <div>
        loose = re.search(r"""(?is)<div\b[^>]*class=["'][^"']*\barticle-body\b[^>]*>(.*?)(?:</article>|$)""", body)
        lines = re.split(r"(?i)<br\b[^>]*>|</?(?:div|p|h\d|li)\b[^>]*>", loose.group(1)) if loose else []
        text = max(text, "\n".join(t for t in map(_plain, lines) if len(t) >= 30), key=len)
    # Some pages only carry the text in their structured data.
    full = max((_plain(d["articleBody"]) for d in data if isinstance(d.get("articleBody"), str)),
               key=len, default="")
    if len(full) > 400 or len(full) > len(text):
        text = full
    lead = _meta(page, "og:description", "description")
    if lead and lead.rstrip(".… ")[:60] not in text:
        text = f"{lead}\n{text}"
    return {"title": title, "published": _published(page, data), "text": text[:MAX_TEXT],
            "free": free}


# --- fetching -------------------------------------------------------------

class Reader:
    """Fetches pages one at a time, with a pause between requests."""

    def __init__(self, cache=None, pause=PAUSE, opener=None):
        self.cache = Path(cache) if cache else None
        self.pause = pause
        self.open = opener or self._open
        self.robots = {}
        self.last = 0.0

    def _open(self, url):
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            raw = response.read(MAX_BYTES)
            return raw.decode(response.headers.get_content_charset() or "utf-8", "replace")

    def fetch(self, url):
        wait = self.last + self.pause - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        try:
            return self.open(url)
        except http.client.HTTPException as error:  # e.g. the connection was cut
            raise OSError(f"{type(error).__name__}: {error}") from error
        finally:
            self.last = time.monotonic()

    def allowed(self, url):
        """True if robots.txt lets us in and does not shut out the AI service."""
        parts = urlsplit(url)
        site = f"{parts.scheme}://{parts.netloc}"
        if site not in self.robots:
            rules = RobotFileParser()
            try:
                rules.parse(self.fetch(f"{site}/robots.txt").splitlines())
            except urllib.error.HTTPError as error:
                if error.code in (404, 410):
                    rules.allow_all = True  # no rules published
                else:
                    rules.disallow_all = True
            except OSError:
                rules.disallow_all = True  # unknown rules: stay out
            self.robots[site] = rules
        rules = self.robots[site]
        return all(rules.can_fetch(agent, url) for agent in [USER_AGENT, *AI_AGENTS])

    def read(self, url):
        """Fetch and parse one article. Raises ArticleError if it cannot be used."""
        url = ascii_url(url)
        saved = self.cache and self.cache / f"{hashlib.sha256(url.encode()).hexdigest()[:20]}.json"
        if saved and saved.exists():
            data = json.loads(saved.read_text("utf-8"))
            data["published"] = data["published"] and datetime.fromisoformat(data["published"])
            return data
        if not self.allowed(url):
            raise ArticleError(f"robots.txt does not allow it: {url}")
        try:
            article = parse(self.fetch(url))
        except OSError as error:
            raise ArticleError(f"{url}: {error}") from error
        if not article["free"]:
            raise ArticleError(f"for subscribers only: {url}")
        if not article["title"] or len(article["text"]) < 150:
            raise ArticleError(f"no readable text: {url}")
        if saved:
            self.cache.mkdir(parents=True, exist_ok=True)
            published = article["published"] and article["published"].isoformat()
            saved.write_text(json.dumps({**article, "published": published, "url": url},
                                        ensure_ascii=False), "utf-8")
        return article
