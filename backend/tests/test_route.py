import io
import urllib.error
import urllib.request

import numpy as np
import pytest

from backend.planner import CORRIDOR_MOTORWAY_KM, ONE_CALL_STATIONS, net_saving, same_side
from backend.routing import NoRoute, OpenRouteService, RoutingBusy, RoutingError
from conftest import FakeProvider, row

# The fake route runs due south along longitude -8.5, from 39.5 to 38.5 (111 km).
TRIP = {"from": "39.5,-8.5", "to": "38.5,-8.5", "fuel": 2101}
KM = 1 / (111.195 * np.cos(np.radians(39.0)))  # one km east, in degrees


def station(id, price, lat, km_east=0.0, **extra):
    return row(id, price, lat=lat, lon=-8.5 + km_east * KM, **extra)


def area(id, price, lat, **extra):
    return station(id, price, lat, 0.05, type="Auto-estrada", **extra)


def get(client, **params):
    response = client.get("/api/route", params={**TRIP, **params})
    assert response.status_code == 200, response.text
    return response.json()


def test_worked_example():
    assert net_saving(1.70, 1.60, 40, 5, 6) == pytest.approx(3.52)


def test_breakdown_and_saving(make_client):
    """The brief's example: 0.10 EUR/L cheaper, 6 min and 5 km of detour."""
    class Fixed(FakeProvider):
        def matrix(self, sources, destinations):
            # rows: origin, area, cheap; columns: area, cheap, destination
            s = np.array([[900, 1000, 3600], [0, 0, 2700], [0, 0, 2960]], float)
            m = np.array([[30e3, 40e3, 100e3], [0, 0, 70e3], [0, 0, 65e3]], float)
            return s, m
    r = get(make_client({2101: [area(1, "1,700 €", 39.2), station(2, "1,600 €", 39.1, 2)]}, Fixed()))
    best = r["best"]
    assert best["id"] == 2
    assert (best["detour_min"], best["fill_min"], best["total_min"]) == (6, 5, 11)
    assert best["detour_km"] == 5 and best["net_saving"] == pytest.approx(3.52)
    assert best["trip_min"] == r["fastest_min"] + 11
    assert r["reference"] == dict(kind="service_area", price=1.7, station="Posto 1")
    assert r["on_route_option"]["id"] == 1 and r["on_route_option"]["detour_min"] == 0


class Detours(FakeProvider):
    """Detour minutes given per price, so each station's detour is explicit."""

    def __init__(self, minutes):
        super().__init__()
        self.minutes = minutes  # {(lat, lon): minutes}

    def matrix(self, sources, destinations):
        n = len(destinations)
        seconds, metres = np.zeros((n, n)), np.zeros((n, n))
        seconds[0, -1] = 3600
        for i, spot in enumerate(destinations[:-1]):
            seconds[0, i], seconds[i + 1, -1] = 1800, 1800 + 60 * self.minutes[spot]
        return seconds, metres


def trip(make_client, stations, **params):
    """stations: {id: (price, detour minutes)}"""
    rows = {i: station(i, p, 38.6 + i / 20, 1) for i, (p, _) in stations.items()}
    minutes = {(rows[i]["Latitude"], rows[i]["Longitude"]): m for i, (_, m) in stations.items()}
    return get(make_client({2101: list(rows.values())}, Detours(minutes)), **params)


def test_detours_over_ten_minutes_are_never_offered(make_client):
    r = trip(make_client, {1: ("1,500 €", 34), 2: ("1,700 €", 10), 3: ("1,400 €", 11)})
    assert [s["id"] for s in r["stations"]] == [2] and r["n_beyond_detour"] == 2


def test_slider_lowers_the_limit_but_cannot_raise_it(make_client):
    stations = {1: ("1,500 €", 8), 2: ("1,700 €", 3)}
    assert trip(make_client, stations)["best"]["id"] == 1
    assert trip(make_client, stations, max_detour_min=5)["best"]["id"] == 2
    none = trip(make_client, stations, max_detour_min=0)
    assert none["best"] is None and none["n_beyond_detour"] == 2
    over = make_client({2101: [station(1, "1,6 €", 39)]}, FakeProvider()).get(
        "/api/route", params={**TRIP, "max_detour_min": 11})
    assert over.status_code == 422


def test_ranking_weighs_time_against_money(make_client):
    # 40 L: station 1 saves 0.80 EUR more but takes 8 min longer, worth 1.33 EUR at 10 EUR/h.
    stations = {1: ("1,600 €", 10), 2: ("1,620 €", 2)}
    assert trip(make_client, stations)["best"]["id"] == 2
    assert trip(make_client, stations, time_value=0)["best"]["id"] == 1


def test_every_stop_within_the_limit_is_listed(make_client):
    """A stop that is slower and dearer than another is still an option for someone."""
    r = trip(make_client, {1: ("1,600 €", 4), 2: ("1,650 €", 9), 3: ("1,620 €", 2)})
    assert {s["id"] for s in r["stations"]} == {1, 2, 3}


def test_cheap_stations_at_the_ends_do_not_hide_the_middle(make_client):
    """Lisboa to Porto used to list only stations near the two cities."""
    ends = [station(i, "1,500 €", 39.49 if i % 2 else 38.51, 1) for i in range(1, 201)]
    middle = [station(500 + i, "1,600 €", 38.7 + i / 10, 1) for i in range(6)]
    provider = FakeProvider()
    r = get(make_client({2101: ends + middle}, provider))
    assert {s["id"] for s in r["stations"]} == {s["Id"] for s in ends + middle}
    assert provider.calls == ["route", ("matrix", 1, 207), ("matrix", 206, 1)]


def test_both_ways_of_measuring_agree(make_client):
    rows = [station(i, "1,600 €", 38.6 + i / 100, i % 5) for i in range(1, ONE_CALL_STATIONS + 2)]
    many = get(make_client({2101: rows}, FakeProvider()))["stations"]
    few = get(make_client({2101: rows[:-1]}, FakeProvider()))["stations"]
    detours = {s["id"]: (s["detour_min"], s["detour_km"]) for s in many}
    assert len(many) == len(few) + 1
    assert all(detours[s["id"]] == (s["detour_min"], s["detour_km"]) for s in few)


def test_two_routing_calls_then_cached(make_client):
    provider = FakeProvider()
    client = make_client({2101: [station(i, "1,600 €", 39.0, i / 10) for i in range(1, 31)]}, provider)
    get(client)
    assert provider.calls == ["route", ("matrix", 31, 31)]
    get(client, litres=20, max_detour_min=3, time_value=0)
    assert len(provider.calls) == 2


def test_corridor_is_wider_along_motorways(make_client):
    rows = {2101: [station(1, "1,600 €", 39.0, 2), station(2, "1,500 €", 39.0, 8),
                   station(3, "1,400 €", 39.0, CORRIDOR_MOTORWAY_KM + 1)]}
    assert {s["id"] for s in get(make_client(rows, FakeProvider(motorway=True)))["stations"]} == {1, 2}


def test_corridor_is_narrow_on_other_roads(make_client):
    rows = {2101: [station(1, "1,600 €", 39.0, 2), station(2, "1,500 €", 39.0, 8)]}
    r = get(make_client(rows, FakeProvider(motorway=False)))
    assert [s["id"] for s in r["stations"]] == [1]
    assert r["reference"]["kind"] == "average"


def test_service_areas_are_kept_even_if_expensive(make_client):
    rows = [station(i, "1,600 €", 39.0, 1) for i in range(1, 31)] + [area(99, "1,900 €", 39.2)]
    r = get(make_client({2101: rows}, FakeProvider()))
    assert r["on_route_option"]["id"] == 99 and r["reference"]["price"] == 1.9
    assert len(r["stations"]) == 31


def test_service_area_across_the_motorway_is_a_detour(make_client):
    a = area(1, "1,700 €", 39.2)
    far = FakeProvider(penalty={(a["Latitude"], a["Longitude"]): 10})
    r = get(make_client({2101: [a, station(2, "1,690 €", 39.0, 1)]}, far))
    assert r["on_route_option"] is None and r["reference"]["kind"] == "average"


def test_dgeg_direction_settles_the_side(make_client, tmp_path):
    """The router may snap a service area to a nearby local road; 'Sentido' wins."""
    import common
    ours, theirs = area(1, "1,700 €", 39.2), area(2, "1,650 €", 39.3)
    spots = {(a["Latitude"], a["Longitude"]): 10 for a in (ours, theirs)}
    client = make_client({2101: [ours, theirs]}, FakeProvider(penalty=spots))
    conn = common.connect(tmp_path / "test.db")
    conn.execute("UPDATE stations SET direction='Norte-Sul' WHERE station_id=1")
    conn.execute("UPDATE stations SET direction='Sul-Norte' WHERE station_id=2")
    r = get(client)
    assert [(s["id"], s["detour_min"]) for s in r["stations"]] == [(1, 0)]


def test_same_side():
    south, east, diagonal = np.array([-1, 0.2]), np.array([0, 1.0]), np.array([0.2, 1.0])
    assert same_side("Norte-Sul", south) is True
    assert same_side("Sul-Norte", south) is False
    assert same_side("Norte-Sul", east) is None and same_side("Norte-Sul", diagonal) is None
    assert same_side("Norte/Sul", south) is True and same_side("Sul / Norte", south) is False
    assert same_side(None, south) is None


def test_range_limits_stations(make_client):
    rows = {2101: [station(1, "1,700 €", 39.3), station(2, "1,500 €", 38.7)]}
    r = get(make_client(rows, FakeProvider()), range_km=50)
    assert [s["id"] for s in r["stations"]] == [1] and r["must_stop"]
    r = get(make_client(rows, FakeProvider()), range_km=10)
    assert r["best"] is None and r["must_stop"]


def test_enough_range(make_client):
    assert not get(make_client({2101: [station(1, "1,7 €", 39.3)]}, FakeProvider()), range_km=500)["must_stop"]


def test_toll_flag(make_client):
    rows = {2101: [station(1, "1,600 €", 39.0, 3), area(2, "1,900 €", 39.2)]}
    r = get(make_client(rows, FakeProvider()))
    flags = {s["id"]: s["may_add_toll"] for s in [*r["stations"], r["on_route_option"]]}
    assert flags == {1: True, 2: False}
    free = get(make_client(rows, FakeProvider(toll=False)))["stations"]
    assert not any(s["may_add_toll"] for s in free)


def test_unreachable_station_is_dropped(make_client):
    class Broken(FakeProvider):
        def matrix(self, s, d):
            seconds, metres = super().matrix(s, d)
            seconds[0, 0] = np.nan
            return seconds, metres
    rows = {2101: [station(1, "1,500 €", 39.0), station(2, "1,600 €", 39.1)]}
    assert [s["id"] for s in get(make_client(rows, Broken()))["stations"]] == [2]


def test_addresses_are_geocoded(make_client):
    places = {"a": [], "leiria": [dict(lat="39.5", lon="-8.5", name="Leiria")],
              "faro": [dict(lat="38.5", lon="-8.5", name="Faro")]}
    client = make_client({2101: [station(1, "1,600 €", 39.0)]}, FakeProvider(), places)
    r = get(client, **{"from": "Leiria", "to": "Faro"})
    assert (r["origin"]["label"], r["destination"]["label"]) == ("Leiria", "Faro")
    missing = client.get("/api/route", params={**TRIP, "to": "Nenhures"})
    assert missing.status_code == 404


@pytest.mark.parametrize("failure, status, code", [
    (RoutingBusy("quota"), 503, "routing_busy"), (NoRoute("x"), 422, "no_route"),
    (RoutingError("x"), 503, "routing_failed")])
def test_provider_errors(make_client, failure, status, code):
    r = make_client({2101: [station(1, "1,6 €", 39)]}, FakeProvider(fail=failure)).get("/api/route", params=TRIP)
    assert (r.status_code, r.json()["detail"]["code"]) == (status, code)


# --- openrouteservice ---

def test_ors_route_parsing():
    sent = {}

    def post(path, body):
        sent.update(path=path, **body)
        return {"features": [{"geometry": {"coordinates": [[-9, 38], [-9, 39], [-8, 39], [-8, 40]]},
                              "properties": {"summary": {"duration": 60.0, "distance": 1000.0},
                                             "extras": {"waycategory": {"values": [[0, 1, 0], [1, 3, 3]]},
                                                        "tollways": {"values": [[0, 2, 0], [2, 3, 1]]}}}}]}
    r = OpenRouteService("k", "https://x", post).route((38, -9), (40, -8))
    assert sent["coordinates"] == [[-9, 38], [-8, 40]]  # lon, lat
    assert r.points[1].tolist() == [39, -9]
    assert r.motorway.tolist() == [False, True, True] and r.toll.tolist() == [False, True, True]


def test_ors_matrix_parsing():
    sent = {}

    def post(path, body):
        sent.update(body)
        return {"durations": [[0, None], [1, 2]], "distances": [[0, 5], [1, 2]]}
    o, s, d = (38, -9), (39, -9), (40, -9)
    seconds, metres = OpenRouteService("k", "https://x", post).matrix([o, s], [s, d])
    assert sent["locations"] == [[-9, 38], [-9, 39], [-9, 40]]
    assert (sent["sources"], sent["destinations"]) == ([0, 1], [1, 2])
    assert np.isnan(seconds[0, 1]) and metres[0, 1] == 5


@pytest.mark.parametrize("status, body, error", [
    (429, "{}", RoutingBusy), (403, "{}", RoutingBusy),
    (404, '{"error": {"code": 2010}}', NoRoute), (500, "{}", RoutingError)])
def test_ors_http_errors(monkeypatch, status, body, error):
    def fail(request, timeout):
        assert request.get_header("Authorization") == "k"
        raise urllib.error.HTTPError(request.full_url, status, "x", {}, io.BytesIO(body.encode()))
    monkeypatch.setattr(urllib.request, "urlopen", fail)
    with pytest.raises(error):
        OpenRouteService("k", "https://x").route((38, -9), (39, -9))
