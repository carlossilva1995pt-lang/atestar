from datetime import date

import pytest

import collector
import daily
from common import from_iso
from conftest import fuel, ingest, row

DAY = date(2026, 12, 11)
LATER = from_iso("2027-12-31T00:00:00Z")


def build(conn, day=DAY, now=LATER):
    daily.build_day(conn, day, now)
    return {r["station_id"]: r for r in conn.execute(
        "SELECT * FROM daily_station_price WHERE date = ?", (day.isoformat(),))}


def region(conn, level, name, brand="ALL", day=DAY):
    r = conn.execute("SELECT avg_price, median_price, min_price, max_price, n_stations "
                     "FROM daily_brand_region WHERE date=? AND level=? AND region=? AND brand=?",
                     (day.isoformat(), level, name, brand)).fetchone()
    return r and tuple(r)


def test_time_weighted_average(conn):
    ingest(conn, "2026-12-10T10:07:00Z", row())
    ingest(conn, "2026-12-11T12:07:00Z", row(price="1,500 €", updated="2026-12-11 12:00"))
    r = build(conn)[1]
    assert r["avg_price"] == pytest.approx(1.55)
    assert (r["closing_price"], r["day_min"], r["day_max"], r["n_changes"]) == (1.5, 1.5, 1.6, 1)


def test_average_is_not_mean_of_prices(conn):
    ingest(conn, "2026-12-10T10:07:00Z", row())
    ingest(conn, "2026-12-11T18:07:00Z", row(price="1,500 €", updated="2026-12-11 18:00"))
    assert build(conn)[1]["avg_price"] == pytest.approx(1.575)


def test_first_day_counts_only_known_hours(conn):
    ingest(conn, "2026-12-11T09:07:00Z", row(updated="2026-12-11 06:00"))
    ingest(conn, "2026-12-11T18:07:00Z", row(price="1,500 €", updated="2026-12-11 18:00"))
    r = build(conn)[1]
    assert r["avg_price"] == pytest.approx((1.6 * 12 + 1.5 * 6) / 18, abs=1e-5)
    assert r["n_changes"] == 1


def test_first_price_is_not_a_change(conn):
    ingest(conn, "2026-12-11T09:07:00Z", row(updated="2026-12-11 06:00"))
    r = build(conn)[1]
    assert (r["avg_price"], r["n_changes"]) == (1.6, 0)


def test_change_at_midnight_counts_once(conn):
    ingest(conn, "2026-12-10T10:07:00Z", row())
    ingest(conn, "2026-12-11T00:07:00Z", row(price="1,500 €", updated="2026-12-11 00:00"))
    r = build(conn)[1]
    assert (r["avg_price"], r["day_max"], r["n_changes"]) == (1.5, 1.5, 1)
    ingest(conn, "2026-12-11T01:07:00Z", row(price="1,500 €", updated="2026-12-11 00:00"))
    assert build(conn, date(2026, 12, 10))[1]["n_changes"] == 0


def test_closed_station_drops_out(conn):
    ingest(conn, "2026-12-10T10:07:00Z", row(), row(2))
    ingest(conn, "2026-12-11T10:07:00Z", row(2), complete=False)
    assert set(build(conn, date(2026, 12, 10))) == {1, 2}
    assert set(build(conn)) == {2}


def test_discontinued_fuel(conn):
    ingest(conn, "2026-12-10T10:07:00Z", row(), row(2))
    ingest(conn, "2026-12-11T11:00:00Z", row(), row(2))
    ingest(conn, "2026-12-11T12:00:00Z", row(2))
    r = build(conn)[1]
    assert (r["avg_price"], r["closing_price"], r["n_changes"]) == (1.6, None, 0)
    ingest(conn, "2026-12-12T12:00:00Z", row(2))
    assert set(build(conn, date(2026, 12, 12))) == {2}


def test_past_days_keep_the_old_brand(conn):
    ingest(conn, "2026-12-11T10:07:00Z", row(Marca="CEPSA"))
    ingest(conn, "2026-12-12T10:07:00Z", row(Marca="MOEVE"))
    assert build(conn)[1]["brand"] == "CEPSA"
    assert build(conn, date(2026, 12, 12))[1]["brand"] == "MOEVE"
    assert region(conn, "national", "Portugal", "CEPSA")[4] == 1
    assert region(conn, "national", "Portugal", "MOEVE") is None


def test_regional_aggregates(conn):
    ingest(conn, "2026-12-11T10:07:00Z",
           row(1, "1,500 €"), row(2, "1,600 €"), row(3, "1,900 €", Marca="BP"),
           row(4, "1,400 €", Municipio="Seixal"),
           row(5, "2,000 €", Municipio="Lisboa", Distrito="Lisboa"))
    build(conn)

    def near(level, name, brand, *expected):
        assert region(conn, level, name, brand) == pytest.approx(expected, abs=1e-5)
    near("municipality", "Almada", "ALL", 5 / 3, 1.6, 1.5, 1.9, 3)
    near("municipality", "Almada", "GALP", 1.55, 1.55, 1.5, 1.6, 2)
    near("district", "Setúbal", "ALL", 1.6, 1.55, 1.4, 1.9, 4)
    near("district", "Setúbal", "BP", 1.9, 1.9, 1.9, 1.9, 1)
    near("national", "Portugal", "ALL", 1.68, 1.6, 1.4, 2.0, 5)
    near("national", "Portugal", "GALP", 1.625, 1.55, 1.4, 2.0, 4)


def test_fuels_are_not_mixed(conn):
    collector.store(conn, [fuel(row()), fuel(row(price="1,900 €"), id=3201)],
                    "2026-12-11T10:07:00Z")
    build(conn)
    assert {tuple(r) for r in conn.execute(
        "SELECT fuel, avg_price FROM daily_brand_region WHERE brand='ALL'")} \
        == {(2101, 1.6), (3201, 1.9)}


def test_rebuild_is_idempotent(conn):
    ingest(conn, "2026-12-10T10:07:00Z", row(), row(2, "1,700 €"))
    ingest(conn, "2026-12-11T12:07:00Z", row(price="1,500 €", updated="2026-12-11 12:00"), row(2, "1,700 €"))

    def dump():
        build(conn)
        return [[tuple(r) for r in conn.execute(f"SELECT * FROM {t} ORDER BY 1,2,3,4,5")]
                for t in ("daily_station_price", "daily_brand_region")]
    assert dump() == dump()


@pytest.mark.parametrize("day, before, change_local, seen, hours_before, total", [
    (date(2026, 3, 29), "2026-03-28T10:00:00Z", "2026-03-29 12:00", "2026-03-29T11:07:00Z", 11, 23),
    (date(2026, 10, 25), "2026-10-24T10:00:00Z", "2026-10-25 12:00", "2026-10-25T12:07:00Z", 13, 25),
])
def test_daylight_saving_days(conn, day, before, change_local, seen, hours_before, total):
    ingest(conn, before, row(updated="2026-03-01 08:00"))
    ingest(conn, seen, row(price="1,500 €", updated=change_local))
    expected = (1.6 * hours_before + 1.5 * (total - hours_before)) / total
    assert build(conn, day)[1]["avg_price"] == pytest.approx(expected, abs=1e-5)


def test_day_in_progress_runs_up_to_now(conn):
    ingest(conn, "2026-12-10T10:07:00Z", row())
    ingest(conn, "2026-12-11T06:07:00Z", row(price="1,500 €", updated="2026-12-11 06:00"))
    r = build(conn, now=from_iso("2026-12-11T08:00:00Z"))[1]
    assert r["avg_price"] == pytest.approx(1.575)
    with pytest.raises(ValueError):
        daily.build_day(conn, date(2026, 12, 12), from_iso("2026-12-11T08:00:00Z"))


def test_days_before_the_first_run_are_skipped(tmp_path, capsys):
    db = str(tmp_path / "x.db")
    assert daily.main(["--db", db]) == 1
    conn = daily.connect(db)
    ingest(conn, "2026-12-10T10:07:00Z", row())
    daily.main(["--db", db, "--start", "2026-12-09", "--end", "2026-12-10"])
    assert [r[0] for r in conn.execute("SELECT DISTINCT date FROM daily_station_price")] == ["2026-12-10"]
