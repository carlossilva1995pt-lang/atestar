import sys
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
for folder in (ROOT, ROOT / "pipeline"):
    sys.path.insert(0, str(folder))

import collector  # noqa: E402
import common  # noqa: E402
from backend.app import create_app  # noqa: E402
from backend.data import Data  # noqa: E402
from backend.geocode import Geocoder  # noqa: E402
from backend.routing import Route, RoutingProvider  # noqa: E402

SEEN = "2026-12-15T13:40:35Z"
NOW = common.from_iso("2026-12-15T14:00:00Z")  # a Tuesday


def row(id, price, brand="GALP", lat=38.68, lon=-9.16, municipality="Almada",
        district="Setúbal", updated="2026-12-15 08:00", type="Outro", address="Rua A"):
    return {"Id": id, "Nome": f"Posto {id}", "TipoPosto": type, "Municipio": municipality,
            "Preco": price, "Marca": brand, "DataAtualizacao": updated, "Distrito": district,
            "Morada": address, "Localidade": municipality, "CodPostal": "2800-001",
            "Latitude": lat, "Longitude": lon}


def make_db(path, fuels):
    """fuels: {fuel id: [rows]}"""
    conn = common.connect(path)
    collector.store(conn, [collector.FuelFetch(f, f"Fuel {f}", "litro", rows, True)
                           for f, rows in fuels.items()], SEEN)
    return conn


class FakeProvider(RoutingProvider):
    """A straight motorway going south at 120 km/h, 1 degree of latitude long.

    Driving from a to b costs the straight-line distance, plus `penalty` minutes
    each way for the stations listed there.
    """
    attribution = "fake"

    def __init__(self, motorway=True, toll=True, penalty=None, fail=None):
        self.motorway, self.toll, self.fail = motorway, toll, fail
        self.penalty, self.calls = penalty or {}, []

    def route(self, origin, destination):
        self.calls.append("route")
        if self.fail:
            raise self.fail
        points = np.linspace(origin, destination, 200)
        km = self._km(origin, destination)
        flags = np.ones(199, bool)
        return Route(points, km * 30, km * 1000, flags & self.motorway, flags & self.toll)

    @staticmethod
    def _km(a, b):
        return float(np.hypot((a[0] - b[0]) * 111.195,
                              (a[1] - b[1]) * 111.195 * np.cos(np.radians(a[0]))))

    def matrix(self, sources, destinations):
        self.calls.append(("matrix", len(sources), len(destinations)))
        km = np.array([[self._km(s, d) for d in destinations] for s in sources])
        extra = np.array([[60 * (self.penalty.get(s, 0) + self.penalty.get(d, 0))
                           for d in destinations] for s in sources])
        return km * 30 + extra, km * 1000


@pytest.fixture
def make_client(tmp_path):
    def make(fuels, provider=None, places=None):
        path = tmp_path / "test.db"
        for old in tmp_path.glob("test.db*"):
            old.unlink()
        make_db(path, fuels).close()
        geocoder = Geocoder(":memory:", lambda q: (places or {}).get(q, []))
        geocoder._last = -100.0
        return TestClient(create_app(Data(str(path)), geocoder, provider, lambda: NOW))
    return make
