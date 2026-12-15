"""The four real trips from the brief, against the real openrouteservice.

Uses about 12 calls of the daily quota, so it only runs on request:
    ATESTAR_LIVE=1 .venv/bin/python -m pytest backend/tests/test_live_trips.py
"""
import os

import pytest

import collector
import common
from backend import config
from backend.data import Data
from backend.planner import Planner, corridor
from backend.routing import OpenRouteService
from conftest import NOW, ROOT, SEEN

pytestmark = pytest.mark.skipif(not os.environ.get("ATESTAR_LIVE"), reason="set ATESTAR_LIVE=1")

ALMADA, LISBOA, LEIRIA = (38.6790, -9.1569), (38.7369, -9.1427), (39.7436, -8.8071)
FARO, PORTO, BRAGA = (37.0194, -7.9322), (41.1496, -8.6110), (41.5454, -8.4265)
DIESEL = 2101


@pytest.fixture(scope="module")
def snap(tmp_path_factory):
    path = tmp_path_factory.mktemp("live") / "live.db"
    conn = common.connect(path)
    collector.store(conn, collector.load_snapshot(ROOT / "samples/full_20261215T1340Z"), SEEN)
    conn.close()
    return Data(str(path)).snapshot()


@pytest.mark.parametrize("start, end, km, minutes, ours, theirs", [
    (ALMADA, LISBOA, (9, 16), (12, 30), [], []),
    (LISBOA, LEIRIA, (130, 155), (75, 110), ["Aveiras Cima (S/N)", "Santarém (Este)", "(LIS/LRA)"],
     ["Aveiras Cima (N/S)", "Santarém (Oeste)", "(LRA/LIS)"]),
    (LISBOA, FARO, (265, 290), (145, 195), ["Aljustrel (N/S)", "ALMODÔVAR (LIS/ALG)", "(Loulé/Faro)"],
     ["Aljustrel (S/N)", "ALMODÔVAR (ALG/LIS)", "(Faro/Loulé)"]),
    (PORTO, BRAGA, (48, 62), (35, 60), ["Trofa (Por/Bra)"], ["Trofa (Bra/Por)"]),
])
def test_trip(snap, start, end, km, minutes, ours, theirs):
    planner = Planner(OpenRouteService(config.ORS_API_KEY, config.ORS_BASE_URL))
    plan = planner.plan(snap, start, end, DIESEL, NOW)
    assert km[0] < plan["distance_km"] < km[1] and minutes[0] < plan["fastest_min"] < minutes[1]
    assert plan["best"] and all(s["total_min"] == s["detour_min"] + 5 for s in plan["stations"])
    if plan["distance_km"] > 100:  # something to choose from all the way, not just at the ends
        third = plan["distance_km"] / 3
        assert any(third < s["along_km"] < 2 * third for s in plan["stations"])

    # Cached by now, so this costs no further calls.
    key = tuple(round(x, 3) for x in (*start, *end))
    candidates = corridor(planner._route(start, end, key), snap.located(DIESEL)[0])
    candidates = [c for c in candidates if not c.station.prices[DIESEL].suspect]
    usable = [c for c in candidates if not (c.service_area and c.same_side is False)]
    measured = planner.measure(usable, start, end, key)
    on_route = " | ".join(c.station.name for c in measured if c.on_route)
    assert all(name in on_route for name in ours), on_route
    assert not any(name in on_route for name in theirs), on_route
    assert all(c.detour_s == 0 for c in measured if c.on_route)
    assert bool(ours) == (plan["reference"]["kind"] == "service_area")
