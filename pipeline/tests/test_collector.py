import json
from pathlib import Path

import pytest

import collector
from common import DgegError
from conftest import changes, fuel, ingest, row

T1, T2, T3 = "2026-12-10T10:07:00Z", "2026-12-10T11:07:00Z", "2026-12-10T12:07:00Z"
SAMPLES = Path(__file__).resolve().parents[2] / "samples"


def current(conn):
    return {(r["station_id"], r["fuel"]): r["price"]
            for r in conn.execute("SELECT * FROM current_prices")}


def test_first_snapshot(conn):
    run = ingest(conn, T1, row())
    assert (run["first_prices"], run["changes_logged"], run["status"]) == (1, 0, "ok")
    assert changes(conn) == [(1.6, "2026-12-10T08:00:00Z")]


def test_unchanged_snapshot_logs_nothing(conn):
    ingest(conn, T1, row())
    run = ingest(conn, T2, row())
    assert run["first_prices"] + run["changes_logged"] + run["discontinued"] == 0
    assert len(changes(conn)) == 1


def test_price_change_logs_one_row(conn):
    ingest(conn, T1, row(), row(2))
    run = ingest(conn, T2, row(price="1,550 €", updated="2026-12-10 10:30"), row(2))
    assert run["changes_logged"] == 1
    assert changes(conn)[1:] == [(1.55, "2026-12-10T10:30:00Z")]
    assert len(changes(conn, 2)) == 1


def test_reconfirmed_price_moves_dgeg_time_only(conn):
    ingest(conn, T1, row())
    ingest(conn, T2, row(updated="2026-12-10 11:00"))
    state = conn.execute("SELECT * FROM current_prices").fetchone()
    assert state["dgeg_updated_at"] == "2026-12-10T11:00:00Z"
    assert state["valid_from"] == "2026-12-10T08:00:00Z"
    assert len(changes(conn)) == 1


@pytest.mark.parametrize("updated", [
    "2026-12-10 07:00",  # older than the last change
    "2026-12-10 08:00",  # same as the last change
    "2026-12-10 23:00",  # in the future
    None,
])
def test_unusable_dgeg_time_falls_back_to_seen_at(conn, updated):
    ingest(conn, T1, row())
    ingest(conn, T2, row(price="1,550 €", updated=updated))
    assert changes(conn)[1:] == [(1.55, T2)]


def test_brand_change_is_recorded(conn):
    ingest(conn, T1, row(Marca="CEPSA"))
    ingest(conn, T2, row(Marca="CEPSA"))
    ingest(conn, T3, row(Marca="MOEVE"))
    assert [tuple(r) for r in conn.execute("SELECT brand, valid_from FROM station_brands")] \
        == [("CEPSA", T1), ("MOEVE", T3)]
    assert conn.execute("SELECT brand FROM stations").fetchone()[0] == "MOEVE"


def test_empty_values_do_not_overwrite(conn):
    ingest(conn, T1, row())
    ingest(conn, T2, row(Localidade=None, Morada=" ", Latitude=0.0, Longitude=0.0))
    s = conn.execute("SELECT * FROM stations").fetchone()
    assert (s["locality"], s["address"], s["latitude"]) == ("Almada", "Rua A", 38.68)
    assert (s["first_seen"], s["last_seen"]) == (T1, T2)


def test_bad_rows_are_dropped(conn):
    run = ingest(conn, T1, row(), row(2, price="n/d"), row(None), row(3, price="99,000 €"))
    assert (run["rows_fetched"], run["rows_dropped"], run["stations_seen"]) == (4, 3, 1)


# --- discontinued fuels ---

def test_discontinued_and_returned(conn):
    ingest(conn, T1, row(), row(2))
    run = ingest(conn, T2, row(2))
    assert run["discontinued"] == 1
    assert changes(conn)[-1] == (None, T2)
    assert current(conn) == {(2, 2101): 1.6}
    assert ingest(conn, T3, row(2))["discontinued"] == 0  # marked once only
    ingest(conn, "2026-12-10T13:07:00Z", row(), row(2))
    assert changes(conn)[-1] == (1.6, "2026-12-10T13:07:00Z")


def test_incomplete_fetch_discontinues_nothing(conn):
    ingest(conn, T1, row(), row(2))
    run = ingest(conn, T2, row(2), complete=False)
    assert (run["discontinued"], run["status"]) == (0, "partial")
    assert len(current(conn)) == 2


def test_failed_fuel_does_not_affect_others(conn):
    collector.store(conn, [fuel(row(), row(2)), fuel(row(), row(2), id=3201)], T1)
    collector.store(conn, [fuel(row(2)), fuel(id=3201, complete=False)], T2)
    assert set(current(conn)) == {(2, 2101), (1, 3201), (2, 3201)}


def test_unreadable_price_is_not_discontinued(conn):
    ingest(conn, T1, row(), row(2))
    assert ingest(conn, T2, row(price=""), row(2))["discontinued"] == 0
    assert current(conn)[1, 2101] == 1.6


def test_mass_disappearance_is_not_trusted(conn):
    ingest(conn, T1, *[row(i) for i in range(1, 101)])
    run = ingest(conn, T2, *[row(i) for i in range(1, 51)])
    assert (run["discontinued"], run["status"]) == (0, "partial")
    assert len(current(conn)) == 100


# --- runs ---

def test_failure_rolls_back(conn, monkeypatch):
    ingest(conn, T1, row())
    monkeypatch.setattr(collector, "log_run", lambda *a: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        ingest(conn, T2, row(price="1,500 €"), row(2))
    assert current(conn) == {(1, 2101): 1.6}


def test_old_snapshot_is_refused(conn):
    ingest(conn, T2, row())
    with pytest.raises(ValueError):
        ingest(conn, T1, row(price="1,500 €"))


class FakeClient:
    """Serves rows page by page; `fail` lists fuel ids that always error."""

    def __init__(self, rows, total=None, fail=()):
        self.rows, self.total, self.fail, self.calls = rows, total, fail, 0

    def get(self, endpoint, **p):
        self.calls += 1
        if endpoint == "GetTiposCombustiveis":
            return [{"Id": i, "Descritivo": f"F{i}", "UnidadeMedida": "litro"}
                    for i in (2101, 3201)]
        if p["idsTiposComb"] in self.fail:
            raise DgegError("down")
        size, page = p["qtdPorPagina"], p["pagina"]
        total = len(self.rows) if self.total is None else self.total
        return [{**r, "Quantidade": total} for r in self.rows[(page - 1) * size:page * size]]


def test_paging():
    client = FakeClient([row(i) for i in range(1, 6)])
    f = collector.fetch_fuel(client, collector.FuelFetch(2101, "F"), page_size=2)
    assert (len(f.rows), f.complete, client.calls) == (5, True, 3)


def test_short_fetch_is_incomplete():
    f = collector.fetch_fuel(FakeClient([row()], total=2), collector.FuelFetch(2101, "F"))
    assert not f.complete


def test_one_fuel_failing_keeps_the_rest():
    good, bad = collector.fetch_live(FakeClient([row()], fail=[3201]))
    assert good.complete and not bad.complete and bad.error


def test_cli_errors_are_logged_and_live_runs_are_throttled(tmp_path, monkeypatch, capsys):
    db = str(tmp_path / "x.db")
    client = FakeClient([row()])
    monkeypatch.setattr(collector, "DgegClient", lambda: client)
    assert collector.main(["--db", db, "--save-raw", str(tmp_path / "raw")]) == 0
    calls = client.calls
    assert collector.main(["--db", db]) == 0  # skipped, no requests
    assert client.calls == calls and "Skipped" in capsys.readouterr().out
    assert len(collector.load_snapshot(tmp_path / "raw")) == 2
    assert collector.main(["--db", db, "--from-file", str(tmp_path / "none.json")]) == 1
    statuses = [r[0] for r in collector.connect(db).execute("SELECT status FROM collector_runs")]
    assert statuses == ["ok", "error"]


def test_real_snapshot(conn):
    """The whole country, as saved from the live API."""
    fetches = collector.load_snapshot(SAMPLES / "full_20261215T1340Z")
    run = collector.store(conn, fetches, "2026-12-15T13:40:35Z")
    assert run["status"] == "ok"
    assert (run["stations_seen"], run["first_prices"], run["rows_dropped"]) == (3169, 14300, 0)
    s = conn.execute("SELECT * FROM stations WHERE station_id = 67347").fetchone()
    assert (s["brand"], s["municipality"], s["latitude"]) == ("AUCHAN", "Porto", 41.162495)
    p = conn.execute("SELECT * FROM current_prices WHERE station_id = 67347 AND fuel = 2101").fetchone()
    assert (p["price"], p["dgeg_updated_at"]) == (1.699, "2026-12-14T15:40:00Z")
    again = collector.store(conn, fetches, "2026-12-15T14:40:35Z")
    assert again["first_prices"] + again["changes_logged"] + again["discontinued"] == 0


def test_search_sample_has_the_expected_fields():
    rows = json.loads((SAMPLES / "PesquisarPostos_2101_page3.json").read_text("utf-8"))["resultado"]
    assert all(all(v is not None for v in collector.normalise(r).values()) for r in rows)
