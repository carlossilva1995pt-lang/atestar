import json
from datetime import date, datetime, timedelta

import pytest

import outlook
import review
from articles import ArticleError
from common import LISBON, connect, to_iso
import consensus
from consensus import decide
from discover import discover, load_sources, looks_relevant, parse_feed
from extract import ModelError, ModelUnavailable

WEEK = date(2026, 12, 21)
SOURCES = [{"publisher": p, "hosts": [f"{p.lower()}.pt"], "feeds": [f"https://{p.lower()}.pt/feed"]}
           for p in ("A", "B", "C")]


def at(day, hour=0, minute=0):
    return datetime(2026, 12, day, hour, minute, tzinfo=LISBON)


# --- discovery ------------------------------------------------------------

RSS = """<rss><channel><title>A</title>
<item><title><![CDATA[Gas&oacute;leo desce na próxima semana]]></title><link>https://a.pt/1</link>
<pubDate>Fri, 18 Dec 2026 10:00:00 +0000</pubDate></item>
<item><title>Futebol</title><link>https://a.pt/2</link><pubDate>Fri, 18 Dec 2026 10:00:00 +0000</pubDate></item>
<item><title>Gasolina sobe na segunda</title><link>https://other.pt/3</link>
<pubDate>Fri, 18 Dec 2026 10:00:00 +0000</pubDate></item>
<item><title>Gasolina sobe</title><link>https://a.pt/old</link><pubDate>Fri, 04 Dec 2026 10:00:00 +0000</pubDate></item>
<item><title>Gasolina sobe sem data</title><link>https://a.pt/4</link></item></channel></rss>"""
SITEMAP = """<urlset><url><loc>https://b.pt/x</loc><news:news><news:publication_date>2026-12-18T09:00:00.184Z
</news:publication_date><news:title>Combustíveis baixam</news:title></news:news></url></urlset>"""


class FakeReader:
    def __init__(self, pages=None, articles=None, blocked=()):
        self.pages, self.articles, self.blocked = pages or {}, articles or {}, blocked
        self.opened = []

    def allowed(self, url):
        return url not in self.blocked

    def fetch(self, url):
        if url not in self.pages:
            raise OSError("404")
        return self.pages[url]

    def read(self, url):
        self.opened.append(url)
        article = self.articles[url]
        if isinstance(article, Exception):
            raise article
        return article


def test_feeds_and_sitemaps():
    assert [i["url"] for i in parse_feed(RSS)] == ["https://a.pt/1", "https://a.pt/2",
                                                   "https://other.pt/3", "https://a.pt/old"]
    assert parse_feed(RSS)[0]["title"] == "Gasóleo desce na próxima semana"
    assert parse_feed(SITEMAP)[0]["published"].hour == 9


def test_discover_filters_by_headline_date_and_site():
    found, problems = discover(FakeReader({"https://a.pt/feed": RSS, "https://b.pt/feed": SITEMAP}),
                               at(16), at(18, 20), SOURCES)
    assert [i["url"] for i in found] == ["https://b.pt/x", "https://a.pt/1"]
    assert len(problems) == 1 and problems[0].startswith("C:")


def test_blocked_feed_is_not_fetched():
    found, problems = discover(FakeReader({"https://a.pt/feed": RSS}, blocked=["https://a.pt/feed"]),
                               at(16), at(18, 20), SOURCES[:1])
    assert found == [] and "robots" in problems[0]


def test_every_known_forecast_headline_passes_the_filter():
    labels = json.loads((outlook.DEFAULT_DB.parent / "pipeline/evaluation/articles.json")
                        .read_text("utf-8"))
    assert [a["title"] for a in labels if a["is_forecast"] and not looks_relevant(a["title"])] == []


def test_source_list_is_complete_and_has_no_blocked_site():
    for s in load_sources():
        assert s["publisher"] and s["hosts"] and all(f.startswith("https://") for f in s["feeds"])
    text = json.dumps(load_sources())
    assert not any(bad in text for bad in ("cnnportugal", "tvi", "negocios.pt", "expresso", "google"))


# --- consensus ------------------------------------------------------------

def item(publisher, *figures, group=None, status="ok", published="2026-12-18T10:00:00Z"):
    """figures: (diesel cents, tax[, scope])."""
    estimates = [{"source": "ACP", "scope": f[2] if len(f) > 2 else "average",
                  "includes_tax_change": f[1], "expected_prices": [],
                  "changes": [{"fuel": "gasoleo_simples", "cents_low": f[0], "cents_high": f[0],
                               "direction": "up" if f[0] > 0 else "down"}]} for f in figures]
    return {"publisher": publisher, "group": group or publisher, "title": "t", "url": publisher,
            "published": published, "facts": {"status": status, "estimates": estimates,
                                              "problems": []}}


def diesel(*items):
    return decide(items, "gasoleo_simples")


def test_two_close_publishers_agree_on_the_median():
    d = diesel(item("A", (2.0, "no")), item("B", (2.5, "unknown")))
    assert d["agreed"] and d["cents"] == 2.25 and d["tax"] == "before"
    assert [s["publisher"] for s in d["sources"]] == ["A", "B"]


@pytest.mark.parametrize("items, reason", [
    ([item("A", (2, "no"))], "only one publisher"),
    ([item("A", (2, "no")), item("B", (2.6, "no"))], "disagree"),
    ([item("A", (0.2, "no")), item("B", (-0.2, "no"))], "disagree"),
    ([item("A", (2, "no"), (2, "no"))], "only one publisher"),
    ([item("DN", (2, "no"), group="DN"), item("DV", (2, "no"), group="DN")], "only one publisher"),
    ([item("A", (23, "no"), status="review"), item("B", (23, "no"), status="review")], "unusual"),
    ([item("A", (2, "no")), item("B", (2, "no")), item("C", (-3, "no"))], "disagree"),
    ([item("A", (2, "no")), item("B", (2, "no")), item("C", (5, "no")), item("D", (6, "no"))],
     "disagree"),
    ([item("A", (2, "no", "low_cost")), item("B", (2, "no", "low_cost"))], "no figures"),
    ([], "no figures"),
])
def test_no_agreement(items, reason):
    d = diesel(*items)
    assert not d["agreed"] and reason in d["reason"]


def test_before_and_after_tax_are_never_mixed():
    d = diesel(item("A", (-8, "no"), (-5, "yes")), item("B", (-5.3, "yes"), (-8, "no")))
    assert d["agreed"] and d["tax"] == "after" and d["cents"] == -5.15


def test_article_that_does_not_mention_tax_can_confirm_the_after_figure():
    d = diesel(item("A", (-5, "yes")), item("B", (-5, "unknown")))
    assert d["agreed"] and d["tax"] == "after"


def test_old_agreement_is_held_once_someone_counts_the_tax():
    """The real week of 14 December 2026: -8 was agreed, -5 was right."""
    d = diesel(item("ECO", (-8, "no"), (-5, "yes")), item("SAPO", (-8, "no")))
    assert not d["agreed"] and d["cents"] == -5 and "tax" in d["reason"]


def test_only_the_latest_article_of_a_publisher_counts():
    d = diesel(item("A", (9, "no"), published="2026-12-17T10:00:00Z"), item("A", (2, "no")),
               item("B", (2, "no")))
    assert d["agreed"] and d["cents"] == 2


# --- comments -------------------------------------------------------------

@pytest.mark.parametrize("text, expected", [
    ("approve", ("approve", None)), ("Approve.", ("approve", None)), ("`reject`", ("reject", None)),
    ("diesel +2.0", ("set", {2101: 2.0})), ("gasóleo -1,5 gasolina +0,5", ("set", {2101: -1.5, 3201: 0.5})),
    ("petrol 95 −2", ("set", {3201: -2.0})), ("Petrol 0", ("set", {3201: 0.0})),
    ("diesel 2", (None, None)), ("diesel +200", (None, None)), ("thanks", (None, None)),
    ("do not approve", (None, None)), ("> approve\nwhat is this?", (None, None)),
])
def test_commands(text, expected):
    assert review.parse_command(text) == expected


def test_only_the_owner_is_heard():
    comments = [{"id": 1, "body": "approve", "user": {"login": "stranger"}},
                {"id": 2, "body": "reject", "user": {"login": "Owner"}},
                {"id": 3, "body": "approve", "user": {"login": "owner"}}]
    g = review.GitHub("owner/repo", "t", lambda *a: comments)
    assert g.commands(7, 2) == [(3, "approve")]


def test_headlines_cannot_mention_people_or_add_links():
    assert "@someone" not in review._safe("@someone [x](y)") and "\\[x\\]" in review._safe("[x](y)")


# --- the weekly job -------------------------------------------------------

class FakeGitHub:
    def __init__(self):
        self.created, self.edits, self.replies, self.waiting = [], [], [], []

    def create(self, title, text):
        self.created.append((title, text))
        return 5

    def edit(self, issue, **fields):
        self.edits.append(fields)

    def comment(self, issue, text):
        self.replies.append(text)

    def commands(self, issue, after):
        return [c for c in self.waiting if c[0] > after]


@pytest.fixture
def conn(tmp_path):
    return connect(tmp_path / "t.db")


def feed(site):
    return (f"<item><title>Gasóleo desce na segunda</title><link>https://{site}.pt/1</link>"
            f"<pubDate>Fri, 18 Dec 2026 10:00:00 +0000</pubDate></item>")


@pytest.fixture
def world(monkeypatch):
    """Two publishers with one article each; `facts` says what the model reads in them."""
    facts = {"a": item("A", (-2, "no"))["facts"], "b": item("B", (-2, "no"))["facts"]}

    def fake_extract(article, model):
        result = facts[article]
        if isinstance(result, Exception):
            raise result
        return {"is_forecast": True, "effective_date": WEEK.isoformat(), **result}
    monkeypatch.setattr(outlook, "extract", fake_extract)
    reader = FakeReader({f"https://{s}.pt/feed": feed(s) for s in "ab"},
                        {f"https://{s}.pt/1": s for s in "ab"})
    return reader, facts


def run(conn, now, reader, github=None):
    return outlook.step(conn, now, reader, None, github, SOURCES[:2])


@pytest.mark.parametrize("now, expected", [
    (at(17, 11, 59), False), (at(17, 12), True), (at(20, 23), True), (at(21, 1), False)])
def test_search_window(now, expected):
    assert outlook.searching(now) is expected


def test_next_monday():
    assert outlook.next_monday(at(20, 23)) == WEEK and outlook.next_monday(at(21)) == date(2026, 12, 28)


def test_agreed_outlook_is_saved_and_articles_are_read_once(conn, world):
    reader, _ = world
    run(conn, at(18, 12), reader)
    run(conn, at(18, 13), reader)
    run(conn, at(18, 15), reader)
    assert sorted(reader.opened) == ["https://a.pt/1", "https://b.pt/1"]
    saved = outlook.saved_outlook(conn, WEEK)
    assert saved[2101]["cents"] == -2 and saved[2101]["status"] == "auto" and 3201 not in saved
    assert "text" not in conn.execute("SELECT facts FROM news_items").fetchone()[0]


def test_outlook_is_withdrawn_when_agreement_breaks(conn, world):
    reader, facts = world
    run(conn, at(18, 12), reader)
    changed = {"is_forecast": True, "effective_date": WEEK.isoformat(),
               **item("B", (4, "no"))["facts"]}
    conn.execute("UPDATE news_items SET facts = ? WHERE publisher = 'B'", (json.dumps(changed),))
    run(conn, at(18, 13), reader)
    assert outlook.saved_outlook(conn, WEEK) == {}


def test_no_credit_keeps_articles_for_later(conn, world):
    reader, facts = world
    good = dict(facts)
    facts.update(a=ModelUnavailable("no credit"), b=ModelUnavailable("no credit"))
    for hour in (9, 11, 13, 15):
        run(conn, at(18, hour), reader)
    facts.update(good)
    run(conn, at(18, 17), reader)
    assert outlook.saved_outlook(conn, WEEK)[2101]["cents"] == -2


def test_bad_articles_are_given_up_on(conn, world):
    reader, facts = world
    facts["a"] = ModelError("odd answer")
    reader.articles["https://b.pt/1"] = ArticleError("for subscribers only: x")
    for hour in (9, 11, 13, 15, 17):
        run(conn, at(18, hour), reader)
    assert reader.opened.count("https://a.pt/1") == 3 and reader.opened.count("https://b.pt/1") == 1


def test_weekly_limit(conn, world, monkeypatch):
    monkeypatch.setattr(outlook, "MAX_PER_WEEK", 1)
    run(conn, at(18, 12), world[0])
    run(conn, at(18, 15), world[0])
    assert len(world[0].opened) == 1


def test_review_issue_and_comments(conn, world):
    reader, _ = world
    github = FakeGitHub()
    run(conn, at(18, 12), reader, github)
    assert github.created == []  # too early on Friday
    run(conn, at(18, 18), reader, github)
    assert len(github.created) == 1 and "agreed" in github.created[0][1]
    github.waiting = [(10, "diesel -1.0"), (11, "hello")]
    run(conn, at(18, 19), reader, github)
    run(conn, at(18, 20), reader, github)
    saved = outlook.saved_outlook(conn, WEEK)[2101]
    assert (saved["cents"], saved["status"]) == (-1.0, "manual")
    assert len(github.replies) == 2 and len(github.created) == 1
    github.waiting.append((12, "reject"))
    run(conn, at(19, 9), reader, github)
    run(conn, at(19, 12), reader, github)
    assert outlook.saved_outlook(conn, WEEK) == {}
    assert "rejected by you" in github.edits[-1]["body"]


def test_approved_before_tax_gives_way_to_agreed_after_tax(conn):
    before = {2101: diesel(item("A", (-8, "no")))}
    outlook.week_row(conn, WEEK)
    outlook.apply_command(conn, WEEK, "approve", before, at(18, 19))
    outlook.apply_automatic(conn, WEEK, before, at(18, 20))
    assert outlook.saved_outlook(conn, WEEK)[2101]["status"] == "approved"
    after = {2101: diesel(item("A", (-5, "yes")), item("B", (-5, "yes")))}
    outlook.apply_automatic(conn, WEEK, after, at(19, 9))
    assert outlook.saved_outlook(conn, WEEK)[2101]["cents"] == -5


# --- what really happened -------------------------------------------------

@pytest.fixture
def prices(conn, monkeypatch):
    monkeypatch.setattr(outlook, "MIN_STATIONS", 3)
    conn.execute("INSERT INTO fuels VALUES (2101, 'G', 'l'), (3201, 'P', 'l')")
    for s in range(1, 6):
        conn.execute("INSERT INTO stations (station_id, first_seen, last_seen) VALUES (?, '', '')", (s,))

    def log(station, price, when, fuels=(2101, 3201)):
        for fuel in fuels:
            conn.execute("INSERT INTO price_changes VALUES (?, ?, ?, ?, ?)",
                         (station, fuel, price, to_iso(when), to_iso(when)))

    def collected(when):
        conn.execute("INSERT INTO collector_runs (started_at, seen_at, source, status) "
                     "VALUES ('', ?, 'live', 'ok')", (to_iso(when),))
    return log, collected


def test_actual_change_compares_the_same_stations(conn, prices):
    log, collected = prices
    collected(at(15))
    for s in (1, 2, 3):
        log(s, 1.50, at(15))
        log(s, 1.52, at(21, 1))
    log(4, 1.40, at(21, 2))             # new station: not in both
    log(5, 15.0, at(15))                # typo at the source
    collected(at(21, 12))
    assert outlook.measure(conn, WEEK, at(21, 11)) is False
    assert outlook.measure(conn, WEEK, at(21, 12)) is False
    row = conn.execute("SELECT * FROM weekly_actuals WHERE fuel = 2101").fetchone()
    assert (row["cents"], row["n_stations"], row["status"]) == (2.0, 3, "provisional")
    log(1, 1.55, at(22, 9))
    log(1, 1.99, at(22, 15))            # after the cut-off
    assert outlook.measure(conn, WEEK, at(22, 13)) is False  # no collection since Monday
    collected(at(22, 13))
    assert outlook.measure(conn, WEEK, at(22, 16)) is True
    row = conn.execute("SELECT * FROM weekly_actuals WHERE fuel = 2101").fetchone()
    assert (row["cents"], row["status"]) == (3.0, "confirmed")


def test_no_actual_without_history_from_friday(conn, prices):
    log, collected = prices
    collected(at(19))
    for s in (1, 2, 3):
        log(s, 1.5, at(1))
    assert outlook.actual_change(conn, WEEK, 2101, at(21, 12)) is None


def test_issue_gets_the_result_once_and_closes(conn, prices):
    log, collected = prices
    collected(at(15))
    for s in (1, 2, 3):
        log(s, 1.5, at(15))
    collected(at(22, 12))
    outlook.week_row(conn, WEEK)
    conn.execute("UPDATE outlook_weeks SET issue = 5")
    github = FakeGitHub()
    for hour in (12, 13):
        outlook.step(conn, at(22, hour), None, None, github)
    assert len(github.replies) == 1 and github.edits == [{"state": "closed"}]


# --- Direction only, for the site ----------------------------------------------------------

def way(*items):
    t = consensus.trend(items, "gasoleo_simples")
    return t and (t["direction"], t["publishers"])


def test_direction_from_the_news():
    assert way() is None
    assert way(item("A", (-2, "no"))) == ("down", 1)                      # one voice is enough
    assert way(item("A", (-2, "no")), item("B", (-4, "no"))) == ("down", 2)  # figures may differ
    assert way(item("A", (-2, "no")), item("B", (1, "no"))) == ("mixed", 2)  # opposite: no advice
    assert way(item("A", (-2, "no")), item("B", (0.3, "no"))) == ("mixed", 2)  # not more than half
    assert way(item("A", (-2, "no")), item("B", (-1, "no")), item("C", (0.2, "no"))) == ("down", 2)
    assert way(item("A", (0.4, "no")), item("B", (-0.2, "no"))) == ("same", 2)
    # A publisher's newest view, with the tax change counted, replaces its older one.
    assert way(item("A", (-2, "no")), item("A", (1, "yes"), published="2026-12-18T09:00:00Z"),
               item("B", (2, "no"))) == ("up", 2)
    assert way(item("A", (-2, "no"), (1, "yes"))) == ("up", 1)
    # Two figures in one article that point different ways.
    assert way(item("A", (-2, "no"), (1, "no"))) == ("mixed", 1)
    mixed = consensus.trend([item("A", (-2, "no")), item("B", (1, "no"))], "gasoleo_simples")   # each source says which way
    assert sorted(s["direction"] for s in mixed["sources"]) == ["down", "up"]


def test_direction_is_saved_and_follows_the_news(conn, world):
    reader, facts = world
    run(conn, at(18, 12), reader)
    rows = [dict(r) for r in conn.execute("SELECT * FROM weekly_trend")]
    assert [(r["week"], r["fuel"], r["direction"]) for r in rows] == [(WEEK.isoformat(), 2101, "down")]
    assert {s["publisher"] for s in json.loads(rows[0]["sources"])} == {"A", "B"}
    changed = {"is_forecast": True, "effective_date": WEEK.isoformat(), **item("B", (3, "no"))["facts"]}
    conn.execute("UPDATE news_items SET facts = ? WHERE publisher = 'B'", (json.dumps(changed),))
    run(conn, at(18, 13), reader)
    assert conn.execute("SELECT direction FROM weekly_trend").fetchone()[0] == "mixed"
    conn.execute("UPDATE outlook_weeks SET rejected = 1")
    run(conn, at(18, 14), reader)
    assert conn.execute("SELECT COUNT(*) FROM weekly_trend").fetchone()[0] == 0   # "reject" hides it
