import json
from pathlib import Path

import enrich
from common import DgegError, from_iso
from conftest import ingest, row

SAMPLES = Path(__file__).resolve().parents[2] / "samples"
NOW = from_iso("2026-12-11T03:00:00Z")


def sample(name):
    return json.loads((SAMPLES / name).read_text("utf-8"))["resultado"]


class FakeClient:
    def __init__(self, answer):
        self.answer, self.asked = answer, []

    def get(self, endpoint, id):
        self.asked.append(id)
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


def test_parse_real_motorway_station():
    d = enrich.parse_details(sample("GetDadosPosto_86964_autoestrada.json"))
    assert d["hours_weekday"] == d["hours_holiday"] == "Aberto 24 horas"
    assert d["direction"] == "Norte-Sul"
    assert "WC" in json.loads(d["services"]) and "MbWay" in json.loads(d["payment_methods"])


def test_missing_fields_are_tolerated():
    assert set(enrich.parse_details({}).values()) == {None}
    assert enrich.parse_details({"HorarioPosto": None, "Servicos": [{}]})["services"] == "[]"


def test_only_due_stations_are_fetched(conn):
    ingest(conn, "2026-12-10T10:07:00Z", row(1), row(2), row(3))
    conn.execute("UPDATE stations SET details_updated_at='2026-12-09T03:00:00Z' WHERE station_id=1")
    conn.execute("UPDATE stations SET details_updated_at='2026-12-04T03:00:30Z' WHERE station_id=2")
    client = FakeClient(sample("GetDadosPosto_67347.json"))
    assert enrich.enrich(conn, client, now=NOW) == (2, 0)
    assert client.asked == [3, 2]  # new first, then the oldest
    assert conn.execute("SELECT hours_sunday FROM stations WHERE station_id=3").fetchone()[0] \
        == "Aberto 24 horas"
    assert enrich.enrich(conn, client, now=NOW) == (0, 0)


def test_stops_after_repeated_failures(conn):
    ingest(conn, "2026-12-10T10:07:00Z", *[row(i) for i in range(1, 31)])
    client = FakeClient(DgegError("down"))
    assert enrich.enrich(conn, client, now=NOW) == (0, enrich.MAX_CONSECUTIVE_FAILURES)
