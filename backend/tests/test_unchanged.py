"""The first version's screens must keep getting exactly the same answers.

golden.json was recorded before trends were added. Record it again only for a
change to these endpoints that was asked for:  ATESTAR_RECORD=1 pytest -k unchanged
"""
import json
import os
from pathlib import Path

import pytest

from conftest import FakeProvider, row

GOLDEN = Path(__file__).parent / "golden.json"
FUELS = {
    2101: [row(1, "1,900 €", "BP"), row(2, "1,800 €", lat=38.70), row(3, "0,180 €", lat=38.66),
           row(4, "1,700 €", lat=38.90, municipality="Lisboa", district="Lisboa"),
           row(5, "1,850 €", "PRIO", updated="2026-12-01 08:00"),
           row(7, "1,990 €", lat=38.50, type="Auto-estrada")]
    + [row(100 + i, "1,880 €", "REPSOL", lat=39.5, municipality="Leiria", district="Leiria")
       for i in range(30)],
    2105: [row(2, "1,790 €", lat=38.70), row(6, "1,950 €")],
}
REQUESTS = [
    "meta", "fuels", "regions", "map?fuel=2101", "station/1?fuel=2101",
    "region-summary?level=national&region=Portugal&fuel=2101",
    "region-summary?level=district&region=Setúbal&fuel=2101",
    "region-summary?level=municipality&region=Almada&fuel=2105",
    "region-summary?level=municipality&region=Nenhures&fuel=2105",
    "nearby?fuel=2101&lat=38.68&lon=-9.16", "nearby?fuel=2105&lat=39.5&lon=-9.16",
    "route?fuel=2101&from=39.2,-9.16&to=38.2,-9.16",
]


def answers(client):
    return {path: [r.status_code, r.json()] for path in REQUESTS
            for r in [client.get(f"/api/{path}")]}


def test_fuel_answers_are_unchanged(make_client):
    found = answers(make_client(FUELS, FakeProvider()))
    if os.environ.get("ATESTAR_RECORD"):
        GOLDEN.write_text(json.dumps(found, ensure_ascii=False, indent=1, sort_keys=True), "utf-8")
    expected = json.loads(GOLDEN.read_text("utf-8"))
    for path in REQUESTS:
        assert found[path] == expected[path], path
