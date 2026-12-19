import json
import sqlite3
from pathlib import Path

from backend.data import parse_utc
from backend.outlook import outlook
from conftest import row

FUELS = {2101: [row(1, "1,900 €")], 3201: [row(2, "1,800 €")]}
SOURCE = {"publisher": "ECO", "title": "Preços descem", "url": "https://eco.pt/1"}


def trend(fuel, direction, week="2026-12-21"):
    return dict(week=week, fuel=fuel, direction=direction, sources=[SOURCE],
                updated_at="2026-12-18T12:00:00Z")


def test_states():
    saturday = parse_utc("2026-12-19T15:00:00Z")
    assert outlook([], saturday)["state"] == "waiting"
    assert outlook([trend(2101, "down"), trend(3201, "down")], saturday)["state"] == "down"
    assert outlook([trend(2101, "up"), trend(3201, "down")], saturday)["state"] == "split"
    assert outlook([trend(2101, "up"), trend(3201, "mixed")], saturday)["state"] == "split"
    assert outlook([trend(2101, "up")], saturday)["state"] == "split"   # one fuel only
    assert outlook([trend(2101, "mixed"), trend(3201, "mixed")], saturday)["state"] == "mixed"
    assert outlook([trend(2101, "down", week="2026-12-14")], saturday)["state"] == "waiting"
    both = outlook([trend(2101, "down"), trend(3201, "down")], saturday)
    assert both["sources"] == [SOURCE] and both["publishers"] == ["ECO"]   # each article once
    # Sunday night in Lisbon is still before that Monday; from Monday, next week is not known yet.
    assert outlook([trend(2101, "down")], parse_utc("2026-12-20T23:30:00Z"))["week"] == "2026-12-21"
    assert outlook([trend(2101, "down")], parse_utc("2026-12-21T00:30:00Z"))["state"] == "waiting"


def test_the_site_reads_it_with_the_prices(make_client, tmp_path):
    assert make_client(FUELS).get("/api/outlook").json()["state"] == "waiting"
    client = make_client(FUELS)
    conn = sqlite3.connect(tmp_path / "test.db")
    for fuel in (2101, 3201):   # the test clock is Tuesday 15 December
        conn.execute("INSERT INTO weekly_trend VALUES ('2026-12-21', ?, 'up', ?, '2026-12-14T12:00:00Z')",
                     (fuel, json.dumps([SOURCE])))
    conn.commit()
    conn.close()
    r = client.get("/api/outlook").json()
    assert (r["state"], r["week"], r["publishers"]) == ("up", "2026-12-21", ["ECO"])


def test_every_screen_has_the_strip():
    page = (Path(__file__).parents[2] / "frontend" / "index.html").read_text("utf-8")
    assert '<aside id="outlook"' in page


def test_each_source_says_its_direction():
    saturday = parse_utc("2026-12-19T15:00:00Z")
    said = lambda d: [{**SOURCE, "direction": d}]
    same = outlook([dict(trend(2101, "down"), sources=said("down")), dict(trend(3201, "down"), sources=said("down"))], saturday)
    assert same["sources"] == [{**SOURCE, "direction": "down"}]
    split = outlook([dict(trend(2101, "up"), sources=said("up")), dict(trend(3201, "down"), sources=said("down"))], saturday)
    assert split["sources"][0]["direction"] == "mixed"   # one article, one way per fuel
    assert "direction" not in outlook([trend(2101, "down")], saturday)["sources"][0]   # rows saved before this


def test_answers_carry_the_outlook():
    js = Path(__file__).resolve().parents[2] / "frontend" / "js"
    assert "nextWeek" in (js / "home.js").read_text() and "nextWeek" in (js / "route.js").read_text()
