import io
import threading
import urllib.error
import urllib.request
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

import collector
import common
import publish
from backend import config
from backend import data as portal
from backend.app import create_app
from backend.cache import RateLimit, TTLCache
from backend.geocode import Geocoder
from conftest import NOW, FakeProvider, make_db, row

FUELS = {
    2101: [row(1, "1,900 €", "BP"), row(2, "1,800 €", lat=38.70), row(3, "1,820 €", lat=38.66),
           row(4, "1,700 €", lat=38.90, municipality="Lisboa", district="Lisboa"),
           row(5, "1,850 €", "PRIO", lat=0.0, lon=0.0, updated="2026-12-01 08:00")],
    2105: [row(2, "1,790 €", lat=38.70), row(6, "1,950 €")],
    3201: [row(1, "1,950 €", "BP")],
}


def test_meta_and_fuels(make_client):
    client = make_client(FUELS)
    meta = client.get("/api/meta").json()
    assert (meta["last_update"], meta["delayed"], meta["routing"]) == ("2026-12-15T13:40:35Z", False, False)
    assert (meta["n_stations"], meta["n_prices"]) == (6, 8)
    fuels = client.get("/api/fuels").json()
    assert [(f["id"], f["counterpart"]) for f in fuels] == [(2101, 2105), (2105, 2101), (3201, 3205)]


def test_health_fails_when_the_collector_stops(make_client, tmp_path):
    client = make_client(FUELS)
    assert client.get("/api/health").status_code == 200
    late = create_app(portal.Data(str(tmp_path / "test.db")), Geocoder(":memory:"),
                      now=lambda: datetime(2026, 12, 15, 17, tzinfo=timezone.utc))
    assert TestClient(late).get("/api/health").status_code == 503
    assert TestClient(late).get("/api/meta").json()["delayed"]


def test_regions(make_client):
    found = make_client(FUELS).get("/api/regions").json()
    assert {(r["level"], r["region"], r["district"]) for r in found} == {
        ("national", "Portugal", None), ("district", "Lisboa", None), ("district", "Setúbal", None),
        ("municipality", "Almada", "Setúbal"), ("municipality", "Lisboa", "Lisboa")}


def test_map(make_client):
    """The map's averages must match the region screen's."""
    client = make_client(FUELS)
    r = client.get("/api/map", params=dict(fuel=2101)).json()
    stations = [dict(zip(r["fields"], row)) for row in r["stations"]]
    assert {s["id"] for s in stations} == {1, 2, 3, 4}  # 5 has no usable position
    assert stations[0]["price"] == 1.9 and r["last_update"] == "2026-12-15T13:40:35Z"
    for d in r["districts"]:
        region = client.get("/api/region-summary", params=dict(
            level="district", region=d["name"], fuel=2101)).json()
        assert (d["average"], d["n_stations"], d["cheapest"]) == (
            region["average"], region["n_stations"], region["cheapest"]["price"])
    assert (r["national"]["n_stations"], r["national"]["cheapest"]) == (5, 1.7)
    assert client.get("/api/map", params=dict(fuel=1)).status_code == 404


def test_map_ignores_suspect_prices_in_averages(make_client):
    rows = [row(i, "1,800 €") for i in range(1, 40)] + [row(99, "0,180 €")]
    r = make_client({2101: rows}).get("/api/map", params=dict(fuel=2101)).json()
    assert r["national"] == dict(average=1.8, cheapest=1.8, n_stations=39)
    assert [s[0] for s in r["stations"] if s[8]] == [99]


def test_station(make_client):
    client = make_client(FUELS)
    s = client.get("/api/station/2", params=dict(fuel=2101)).json()
    assert (s["price"], [f["id"] for f in s["fuels"]]) == (1.8, [2101, 2105])
    assert s["updated_at"]
    assert client.get("/api/station/4", params=dict(fuel=2105)).status_code == 404


def test_region_summary(make_client):
    client = make_client(FUELS)
    r = client.get("/api/region-summary", params=dict(
        level="municipality", region="Almada", fuel=2101)).json()
    assert r["average"] == pytest.approx((1.9 + 1.8 + 1.82 + 1.85) / 4, abs=1e-4)
    assert [(b["brand"], b["average"], b["n_stations"]) for b in r["brands"]] == [
        ("BP", 1.9, 1), ("PRIO", 1.85, 1), ("GALP", 1.81, 2)]  # highest first
    assert (r["cheapest"]["id"], r["most_expensive"]["id"]) == (2, 1)
    assert r["brands"][2]["most_expensive"]["id"] == 3
    assert r["counterpart"] == dict(fuel=2105, average=1.87, n_stations=2)


def test_region_without_the_fuel(make_client):
    r = make_client(FUELS).get("/api/region-summary", params=dict(
        level="district", region="Lisboa", fuel=3201)).json()
    assert r["average"] is None and r["brands"] == []


@pytest.mark.parametrize("params, status", [
    (dict(level="municipality", region="Atlantis", fuel=2101), 404),
    (dict(level="municipality", region="Almada", fuel=1), 404),
    (dict(level="planet", region="Almada", fuel=2101), 422),
])
def test_region_errors(make_client, params, status):
    assert make_client(FUELS).get("/api/region-summary", params=params).status_code == status


def test_nearby(make_client):
    client = make_client(FUELS)
    r = client.get("/api/nearby", params=dict(lat=38.68, lon=-9.16, fuel=2101)).json()
    assert [s["id"] for s in r["stations"]] == [2, 3, 1]  # by price; far and unlocated left out
    assert r["best"]["id"] == 2
    assert r["best"]["distance_km"] == pytest.approx(2.22, abs=0.01)
    assert [f["id"] for f in r["best"]["fuels"]] == [2101, 2105]
    assert r["counterpart"]["fuel"] == 2105 and r["counterpart"]["price"] == 1.79
    small = client.get("/api/nearby", params=dict(lat=38.68, lon=-9.16, fuel=2101, radius_km=1)).json()
    assert [s["id"] for s in small["stations"]] == [1]


def test_nearby_empty_suggests_the_nearest(make_client):
    r = make_client(FUELS).get("/api/nearby", params=dict(lat=41.5, lon=-8.4, fuel=2101)).json()
    assert r["best"] is None and r["stations"] == [] and r["nearest"]["id"] == 4


def test_nearby_outside_the_mainland(make_client):
    r = make_client(FUELS).get("/api/nearby", params=dict(lat=32.65, lon=-16.9, fuel=2101))
    assert r.status_code == 422 and r.json()["detail"]["code"] == "outside"


def test_stale_flag(make_client):
    r = make_client(FUELS).get("/api/region-summary", params=dict(
        level="municipality", region="Almada", fuel=2101)).json()
    assert {b["brand"]: b["cheapest"]["stale"] for b in r["brands"]} == {
        "BP": False, "PRIO": True, "GALP": False}


def test_suspect_price_is_shown_but_never_the_answer(make_client):
    rows = [row(i, "2,000 €") for i in range(1, 40)] + [row(99, "1,179 €")]
    client = make_client({2105: rows})
    near = client.get("/api/nearby", params=dict(lat=38.68, lon=-9.16, fuel=2105)).json()
    assert near["stations"][0]["id"] == 99 and near["stations"][0]["suspect"]
    assert near["stations"][0]["price"] == 1.179 and near["best"]["price"] == 2.0
    area = client.get("/api/region-summary", params=dict(
        level="national", region="Portugal", fuel=2105)).json()
    assert area["average"] == 2.0 and area["cheapest"]["id"] != 99
    assert [s["id"] for s in area["suspect"]] == [99]


HOURS = dict(weekday="08:00-20:00", saturday="22:00-06:00", sunday="Aberto 24 horas", holiday=None)


@pytest.mark.parametrize("when, expected", [
    ("2026-12-15T10:00", True), ("2026-12-15T21:00", False),   # Tuesday
    ("2026-07-14T19:30", False),                               # 20:30 in Lisbon
    ("2026-12-19T23:00", True), ("2026-12-19T12:00", False),   # Saturday, past midnight
    ("2026-12-20T03:00", True),
])
def test_open_now(when, expected):
    now = datetime.fromisoformat(when).replace(tzinfo=timezone.utc)
    assert portal.open_now(HOURS, now) is expected


def test_open_now_unknown():
    for text in (None, "00:00-00:00", "a combinar"):
        assert portal.open_now(dict(weekday=text), NOW) is None


def test_closed_station_is_not_the_answer(make_client, tmp_path):
    client = make_client(FUELS)
    conn = common.connect(tmp_path / "test.db")
    conn.execute("UPDATE stations SET hours_weekday='08:00-12:00' WHERE station_id=2")
    r = client.get("/api/nearby", params=dict(lat=38.68, lon=-9.16, fuel=2101)).json()
    assert r["stations"][0]["id"] == 2 and r["best"]["id"] == 3


def test_new_collector_run_is_picked_up(make_client, tmp_path):
    client = make_client(FUELS)
    client.get("/api/meta")
    collector.store(common.connect(tmp_path / "test.db"),
                    [collector.FuelFetch(2101, "Fuel 2101", "litro", [row(1, "1,500 €")], True)],
                    "2026-12-15T14:40:00Z")
    meta = client.get("/api/meta").json()
    assert meta["last_update"] == "2026-12-15T14:40:00Z"


def test_remote_prices(make_client, tmp_path, monkeypatch):
    """Downloaded, refreshed after five minutes, and kept when a download fails."""
    make_client(FUELS)
    db = tmp_path / "test.db"
    publish.publish(db, tmp_path / "out")
    state, clock = dict(etag="1", calls=0), [0.0]

    def serve(request, timeout):
        state["calls"] += 1
        if state["etag"] is None:
            raise OSError("down")
        if request.get_header("If-none-match") == state["etag"]:
            raise urllib.error.HTTPError(request.full_url, 304, "", {}, None)
        response = io.BytesIO((tmp_path / "out/current.db.gz").read_bytes())
        response.headers = {"ETag": state["etag"]}
        return response
    monkeypatch.setattr(urllib.request, "urlopen", serve)
    remote = portal.RemoteData("https://x", clock=lambda: clock[0])
    assert remote.snapshot().run["seen_at"] == "2026-12-15T13:40:35Z"
    remote.snapshot()
    assert state["calls"] == 1
    clock[0] = 301
    assert remote.snapshot() and state["calls"] == 2  # not modified

    collector.store(common.connect(db), [collector.FuelFetch(
        2101, "Fuel 2101", "litro", FUELS[2101], True)], "2026-12-15T14:40:00Z")
    publish.publish(db, tmp_path / "out")
    state["etag"], clock[0] = "2", 602
    assert remote.snapshot().run["seen_at"] == "2026-12-15T14:40:00Z"
    state["etag"], clock[0] = None, 903
    assert remote.snapshot().run["seen_at"] == "2026-12-15T14:40:00Z"


def test_visitors_do_not_wait_for_a_download(make_client, tmp_path, monkeypatch):
    make_client(FUELS)
    publish.publish(tmp_path / "test.db", tmp_path / "out")
    started, finish, clock = threading.Event(), threading.Event(), [0.0]

    def serve(request, timeout):
        if clock[0]:
            started.set()
            finish.wait(5)
        response = io.BytesIO((tmp_path / "out/current.db.gz").read_bytes())
        response.headers = {}
        return response
    monkeypatch.setattr(urllib.request, "urlopen", serve)
    remote = portal.RemoteData("https://x", clock=lambda: clock[0])
    remote.snapshot()
    clock[0] = 301
    slow = threading.Thread(target=remote.snapshot)
    slow.start()
    assert started.wait(5)
    other = threading.Thread(target=remote.snapshot)
    other.start()
    other.join(2)
    waited = other.is_alive()
    finish.set()
    slow.join(5)
    other.join(5)
    assert not waited


def test_no_database(tmp_path):
    client = TestClient(create_app(portal.Data(str(tmp_path / "none.db")), Geocoder(":memory:")))
    assert client.get("/api/meta").status_code == 503
    assert client.get("/api/live").status_code == 200  # a restart would not bring prices


# --- geocoding ---

PLACE = dict(lat="38.6765", lon="-9.1651", name="Almada", address=dict(city="Almada", county="Almada"))


def test_geocode(make_client):
    madeira = dict(PLACE, lat="32.65", lon="-16.9", name="Funchal")
    client = make_client(FUELS, places={"almada": [PLACE, PLACE, madeira]})
    assert client.get("/api/geocode", params=dict(q=" Almada ")).json() == [
        dict(label="Almada", lat=38.6765, lon=-9.1651)]
    assert client.get("/api/geocode", params=dict(q="x")).status_code == 422


def feature(lon=-9.24, lat=38.72, **properties):
    return dict(geometry=dict(coordinates=[lon, lat]), properties=dict(countrycode="PT", **properties))


STREET = dict(name="Rua General Firmino Miguel", type="street", county="Lisboa")


def test_suggestions_tell_same_named_streets_apart():
    g = Geocoder(":memory:", photon=lambda q: dict(features=[
        feature(**STREET, district="Carnaxide e Queijas", city="Oeiras", postcode="2790-264"),
        feature(**STREET, district="Vilãs", city="Mafra", postcode="2640-465"),
        feature(**STREET, district="Vilãs", city="Mafra", postcode="2640-465"),  # same street, next segment
        feature(street="Avenida da Liberdade", housenumber="110", type="house", city="Lisboa", postcode="1250-146"),
        feature(name="Almada", type="city", county="Setúbal"),
        feature(name="Paragem", osm_value="platform", city="Almada"),
        feature(lon=-16.9, lat=32.6, name="Funchal", type="city")]))
    found = g.suggest("rua general")
    assert [(s["title"], s["detail"]) for s in found] == [
        ("Rua General Firmino Miguel", "Carnaxide e Queijas, 2790-264 Oeiras"),
        ("Rua General Firmino Miguel", "Vilãs, 2640-465 Mafra"),
        ("Avenida da Liberdade 110", "1250-146 Lisboa"), ("Almada", "distrito de Setúbal")]
    assert found[0]["label"] == "Rua General Firmino Miguel, 2790-264 Oeiras"
    assert (found[0]["lat"], found[0]["lon"]) == (38.72, -9.24)


def test_suggestions_are_cached_capped_and_never_fail():
    calls = []
    g = Geocoder(":memory:", photon=lambda q: calls.append(q) or dict(features=[feature(name="Faro")]))
    assert g.suggest("Faro ") == g.suggest("faro") and len(calls) == 1
    for i in range(200):
        g.suggest(f"rua {i}")
    assert len(calls) == 90 and g.suggest("outra rua") == []

    def down(q):
        raise OSError("down")
    client = TestClient(create_app(portal.Data("x"), Geocoder(":memory:", photon=down)))
    assert client.get("/api/suggest", params=dict(q="Faro")).json() == []
    assert client.get("/api/suggest", params=dict(q="Fa")).status_code == 422


def test_geocode_is_cached():
    calls = []
    g = Geocoder(":memory:", lambda q: calls.append(q) or [PLACE])
    g._last = -100.0
    assert g.search("Almada") == g.search("  ALMADA ")
    assert calls == ["almada"]


def test_geocode_failure(make_client):
    client = make_client(FUELS)

    def down(q):
        raise OSError("down")
    app = create_app(portal.Data("x"), Geocoder(":memory:", down))
    assert TestClient(app).get("/api/geocode", params=dict(q="Faro")).status_code == 503
    assert client.get("/api/geocode", params=dict(q="Faro")).json() == []


# --- limits and caches ---

def test_rate_limit():
    t = [0.0]
    limit = RateLimit(2, 60, lambda: t[0])
    assert [limit.allow("a"), limit.allow("a"), limit.allow("a"), limit.allow("b")] == [True, True, False, True]
    t[0] = 61
    assert limit.allow("a")


def test_ttl_cache():
    t = [0.0]
    cache = TTLCache(10, size=2, clock=lambda: t[0])
    for k in "abc":
        cache.set(k, k)
    assert [cache.get(k) for k in "abc"] == [None, "b", "c"]
    t[0] = 11
    assert cache.get("c") is None


def test_route_errors(make_client):
    q = {"from": "38.7,-9.1", "to": "37.7,-9.1", "fuel": 2101}
    assert make_client(FUELS).get("/api/route", params=q).json()["detail"]["code"] == "routing_off"


def test_route_is_rate_limited(make_client):
    client = make_client(FUELS, FakeProvider())
    q = {"from": "38.7,-9.1", "to": "37.7,-9.1", "fuel": 2101}
    codes = [client.get("/api/route", params=q).status_code for _ in range(21)]
    assert codes == [200] * 20 + [429]


def test_rate_limit_uses_the_address_from_the_host(make_client, monkeypatch):
    client = make_client(FUELS, FakeProvider())
    q = {"from": "38.7,-9.1", "to": "37.7,-9.1", "fuel": 2101}

    def calls(n, header, value):
        return [client.get("/api/route", params=q, headers={header: value(i)}).status_code
                for i in range(n)]
    monkeypatch.setattr(config, "VISITOR_HEADER", "cf-connecting-ip")
    assert calls(21, "cf-connecting-ip", lambda i: "1.1.1.1")[-1] == 429
    assert calls(1, "cf-connecting-ip", lambda i: "2.2.2.2") == [200]
    # A header the host does not write is ignored.
    assert calls(21, "x-real-ip", str)[-1] == 429
