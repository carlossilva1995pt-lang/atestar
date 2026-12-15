import gzip
from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

import collector
import common
import daily
import publish
import weekly
from backend import data as portal
from backend.app import create_app
from backend.geocode import Geocoder
from backend.history import daily_prices, local_history, remote_history
from conftest import row

NOW = common.from_iso("2026-12-30T10:00:00Z")  # a Wednesday; its week starts on the 28th


def ingest(conn, seen, *rows):
    collector.store(conn, [collector.FuelFetch(2101, "Gasóleo simples", "litro", list(rows), True)], seen)


def prices(a, b, c):
    return [row(1, a, updated=None), row(2, b, "BP", updated=None),
            row(3, c, "BP", municipality="Lisboa", district="Lisboa", updated=None)]


@pytest.fixture
def db(tmp_path):
    path = tmp_path / "t.db"
    conn = common.connect(path)
    ingest(conn, "2026-12-15T13:00:00Z", *prices("1,600 €", "1,700 €", "1,900 €"))
    ingest(conn, "2026-12-21T00:00:00Z", *prices("1,620 €", "1,700 €", "1,900 €"))
    ingest(conn, "2026-12-28T00:00:00Z", *prices("1,590 €", "1,710 €", "1,900 €"))
    ingest(conn, "2026-12-30T09:30:00Z", *prices("1,590 €", "1,710 €", "1,900 €"))
    day = date(2026, 12, 15)
    while day <= date(2026, 12, 30):
        daily.build_day(conn, day, NOW)
        day += timedelta(days=1)
    for start in (14, 21, 28):
        weekly.build_week(conn, date(2026, 12, start))
    conn.executemany("INSERT INTO dgeg_average VALUES (2101, ?, ?, 1.5, 1.4, 1.9, 1600)",
                     [((date(2026, 12, 14) + timedelta(days=i)).isoformat(), 1.98 - .01 * (i // 7))
                      for i in range(16)])
    conn.close()
    return path


def client(path, history=True):
    return TestClient(create_app(portal.Data(str(path)), Geocoder(":memory:"), None, lambda: NOW,
                                 local_history(str(path)) if history else None))


def get(path, **params):
    r = client(path).get("/api/trends", params=dict(fuel=2101, **params))
    assert r.status_code == 200, r.text
    return r.json()


def test_region_week_by_week(db):
    r = get(db, level="municipality", region="Almada")
    points = r["series"][0]["points"]
    assert [(p["date"], round(p["average"], 4), p["change_cents"], p["n_days"]) for p in points] == [
        ("2026-12-14", 1.65, None, 6), ("2026-12-21", 1.66, 1.0, 7), ("2026-12-28", 1.65, -1.0, 3)]
    assert (points[2]["low"], points[2]["high"], points[2]["n_stations"]) == (1.59, 1.71, 2)
    assert r["series"][0]["latest"]["date"] == r["this_week"] == "2026-12-28"
    assert r["series"][0]["previous"]["average"] == pytest.approx(1.66)
    assert r["since"] == "2026-12-15"
    # National average of the week: (1.59 + 1.71 + 1.90) / 3 = 1.733
    assert r["series"][0]["vs_national_cents"] == -8.3 and r["series"][0]["vs_region_cents"] == 0


def test_brands_and_comparison(db):
    r = get(db, brands="BP|GALP", level="district", region="Setúbal")
    assert [(s["brand"], s["latest"]["average"], s["vs_region_cents"]) for s in r["series"]] == [
        ("BP", 1.71, 6.0), ("GALP", 1.59, -6.0)]
    assert [b["brand"] for b in r["brands"]] == ["BP", "GALP"]


def test_days_and_periods(db):
    r = get(db, granularity="day", period="4w")
    points = r["series"][0]["points"]
    assert len(points) == 16 and points[-1]["date"] == "2026-12-30"
    assert [p["date"] for p in points if p["change_cents"]] == ["2026-12-21", "2026-12-28"]
    assert r["series"][0]["latest"]["date"] == "2026-12-28"  # the summary stays weekly


def test_dgeg_is_a_separate_series(db):
    r = get(db, source="dgeg", period="all")
    assert [(p["date"], p["change_cents"], p["n_days"]) for p in r["series"][0]["points"]] == [
        ("2026-12-14", None, 7), ("2026-12-21", -1.0, 7), ("2026-12-28", -1.0, 2)]
    assert r["since"] == "2026-12-14" and r["dgeg_available"] and r["averages"] == {}
    assert not get(db, level="district", region="Lisboa")["dgeg_available"]


@pytest.mark.parametrize("params,code", [
    (dict(region="Nenhures"), 404), (dict(brands="A|B|C|D|E|F"), 422),
    (dict(source="dgeg", brands="BP"), 422), (dict(source="dgeg", level="district", region="Lisboa"), 422),
    (dict(granularity="day", period="1y"), 422), (dict(period="2y"), 422), (dict(fuel=999), 404)])
def test_bad_requests(db, params, code):
    assert client(db).get("/api/trends", params={"fuel": 2101, **params}).status_code == code


def test_a_brand_nobody_has_is_empty(db):
    s = get(db, brands="XPTO")["series"][0]
    assert (s["points"], s["latest"], s["previous"], s["vs_region_cents"]) == ([], None, None, None)


def test_station_against_its_municipality(db):
    r = client(db).get("/api/station/1/trend", params=dict(fuel=2101, days=30)).json()
    assert (r["n_days"], r["n_stations"], r["since"]) == (16, 2, "2026-12-15")
    # 6 days 5 cents below, 7 days 4 below, 3 days 6 below
    assert r["difference_cents"] == pytest.approx(-(6 * 5 + 7 * 4 + 3 * 6) / 16, abs=.06)
    assert r["points"][0] == dict(date="2026-12-15", price=1.6, municipality=1.65)
    assert client(db).get("/api/station/77/trend", params=dict(fuel=2101)).status_code == 404
    assert client(db).get("/api/station/1/trend", params=dict(fuel=2101, days=31)).status_code == 422


def test_without_history(db):
    c = client(db, history=False)
    assert c.get("/api/trends", params=dict(fuel=2101)).status_code == 503
    assert c.get("/api/meta").status_code == 200


def test_the_daily_sum_matches_the_pipeline(tmp_path):
    """Including the 25-hour day, 25 October 2026."""
    conn = common.connect(tmp_path / "d.db")
    for seen, price in (("2026-10-23T08:10:00Z", "1,600 €"), ("2026-10-25T03:20:00Z", "1,550 €"),
                        ("2026-10-25T17:45:00Z", "1,655 €"), ("2026-10-27T12:00:00Z", "1,655 €")):
        ingest(conn, seen, row(1, price, updated=None))
    now = common.from_iso("2026-10-27T13:00:00Z")
    days = [date(2026, 10, d) for d in (23, 24, 25, 26, 27)]
    for day in days:
        daily.build_day(conn, day, now)
    theirs = dict(conn.execute("SELECT date, avg_price FROM daily_station_price").fetchall())
    changes = [(p, portal.parse_utc(t)) for p, t in conn.execute(
        "SELECT price, valid_from FROM price_changes ORDER BY valid_from")]
    assert daily_prices(changes, days[0], now) == pytest.approx(theirs, abs=2e-5)


def test_the_suspect_rule_is_the_same_in_both_places():
    assert (daily.SUSPECT_SHARE, daily.SUSPECT_MIN_STATIONS) == (
        portal.SUSPECT_SHARE, portal.SUSPECT_MIN_STATIONS)


def test_published_history_gives_the_same_answer(db, tmp_path, monkeypatch):
    monkeypatch.setattr(publish, "lisbon_today", lambda: date(2026, 12, 30))
    publish.publish(db, tmp_path / "out")
    remote = TestClient(create_app(portal.Data(str(db)), Geocoder(":memory:"), None, lambda: NOW,
                                   remote_history((tmp_path / "out/history.db.gz").as_uri())))
    for path in ("trends?fuel=2101&granularity=day&period=4w", "trends?fuel=2101&source=dgeg",
                 "station/1/trend?fuel=2101"):
        assert remote.get(f"/api/{path}").json() == client(db).get(f"/api/{path}").json()
