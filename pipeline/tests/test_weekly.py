import sqlite3
from datetime import date, timedelta

import pytest

import common
import daily
import dgeg_average
import publish
import weekly
from common import from_iso
from conftest import fuel, ingest, row
from test_publish import unpack

MONDAY = date(2026, 12, 7)
LATER = from_iso("2027-12-31T00:00:00Z")


def days(conn, *offsets, now=LATER):
    # Stations count until they were last seen; these were all seen again afterwards.
    conn.execute("UPDATE stations SET last_seen = '2026-12-31T00:00:00Z'")
    for i in offsets:
        daily.build_day(conn, MONDAY + timedelta(days=i), now)


def week(conn, level="national", region="Portugal", brand="ALL", start=MONDAY):
    r = conn.execute("SELECT avg_price, low, high, n_stations, n_days FROM trend_weekly "
                     "JOIN trend_series USING (series_id) WHERE week=? AND level=? AND region=? "
                     "AND brand=?", (start.isoformat(), level, region, brand)).fetchone()
    return r and tuple(r)


def test_a_week_is_the_mean_of_its_days(conn):
    ingest(conn, "2026-12-06T10:00:00Z", row(updated=None), row(2, "1,800 €", updated=None, Marca="BP"))
    ingest(conn, "2026-12-10T00:00:00Z", row(price="1,500 €", updated=None), row(2, "1,800 €", Marca="BP"))
    days(conn, *range(7))
    weekly.build_week(conn, MONDAY)
    one = (1.6 * 3 + 1.5 * 4) / 7
    assert week(conn, brand="GALP") == (pytest.approx(one, abs=1e-5), 1.5, 1.6, 1, 7)
    assert week(conn) == (pytest.approx((one + 1.8) / 2, abs=1e-5), 1.5, 1.8, 2, 7)
    assert week(conn, "municipality", "Almada") == week(conn, "district", "Setúbal") == week(conn)


def test_weeks_start_on_monday(conn):
    assert weekly.monday(date(2026, 12, 13)) == MONDAY
    assert weekly.monday(date(2026, 12, 14)) == date(2026, 12, 14)
    with pytest.raises(ValueError):
        weekly.build_week(conn, date(2026, 12, 15))


def test_rebuilding_gives_the_same_week(conn):
    ingest(conn, "2026-12-06T10:00:00Z", row(updated=None))
    days(conn, 0, 1)
    weekly.build_week(conn, MONDAY)
    before = list(map(tuple, conn.execute("SELECT * FROM trend_weekly")))
    weekly.build_week(conn, MONDAY)
    assert list(map(tuple, conn.execute("SELECT * FROM trend_weekly"))) == before
    assert conn.execute("SELECT COUNT(*) FROM trend_daily WHERE series_id = 1").fetchone()[0] == 2


def test_a_week_that_lost_days_is_left_alone(conn):
    ingest(conn, "2026-12-06T10:00:00Z", row(updated=None))
    days(conn, *range(7))
    weekly.build_week(conn, MONDAY)
    conn.execute("DELETE FROM daily_station_price WHERE date < '2026-12-10'")
    assert weekly.build_week(conn, MONDAY) is None
    assert week(conn)[4] == 7


def test_suspect_prices_stay_out(conn):
    """Same rule as the site, so both screens show the same average."""
    rows = [row(i, "1,600 €", updated=None) for i in range(1, 31)]
    ingest(conn, "2026-12-06T10:00:00Z", *rows, row(99, "0,160 €", updated=None))
    days(conn, 0)
    weekly.build_week(conn, MONDAY)
    assert week(conn) == (1.6, 1.6, 1.6, 30, 1)
    assert conn.execute("SELECT n_stations, min_price FROM daily_brand_region WHERE level = "
                        "'national' AND brand = 'ALL'").fetchone()[:] == (30, 1.6)
    # The station's own daily price is still there, unaltered.
    assert conn.execute("SELECT avg_price FROM daily_station_price WHERE station_id = 99"
                        ).fetchone()[0] == 0.16


def test_a_typo_corrected_the_same_day_is_not_the_lowest_price(conn):
    rows = [row(i, "1,600 €", updated=None) for i in range(1, 31)]
    ingest(conn, "2026-12-06T10:00:00Z", *rows)
    ingest(conn, "2026-12-07T10:00:00Z", *rows[1:], row(1, "0,160 €", updated=None))
    ingest(conn, "2026-12-07T10:30:00Z", *rows)
    days(conn, 0)
    weekly.build_week(conn, MONDAY)
    assert week(conn)[1] == 1.6


class Dgeg:
    def __init__(self, last):
        self.last, self.calls = last, []

    def get(self, endpoint, **params):
        self.calls.append(params)
        return [{"Data": d, "PrecoMedioSDesc": "1,981 €", "PrecoMedio": "1,923 €",
                 "PrecoMin": "1,699 €", "PrecoMax": "2,199 €", "NumPostos": 1595}
                for d in ("2015-04-20", "2026-12-13", self.last)]


def test_dgeg_average(conn):
    today, client = date(2026, 12, 15), Dgeg("2026-12-14")
    assert dgeg_average.update(conn, client, today) == 2 * len(dgeg_average.FUELS)
    assert tuple(conn.execute("SELECT * FROM dgeg_average").fetchone()) == (
        1120, "2026-12-13", 1.981, 1.923, 1.699, 2.199, 1595)
    assert client.calls[0]["dataIni"] == dgeg_average.FIRST_DAY
    client.calls.clear()
    assert dgeg_average.update(conn, client, today) == 0 and not client.calls
    dgeg_average.update(conn, client, date(2026, 12, 16))
    assert client.calls[0]["dataIni"] == date(2026, 11, 30)


def test_the_history_file(tmp_path):
    db = tmp_path / "a.db"
    conn = common.connect(db)
    today = common.lisbon_today()

    def at(days_ago, price):
        start = common.day_bounds(today - timedelta(days=days_ago))[0]
        ingest(conn, common.to_iso(start), row(price=price, updated=None))
        return common.to_iso(start)
    at(200, "1,300 €")
    before, recent = at(150, "1,400 €"), at(3, "1,500 €")
    at(0, "1,500 €")
    for n in (3, 2, 1):
        daily.build_day(conn, today - timedelta(days=n))
    for n in (0, 7):
        weekly.build_week(conn, weekly.monday(today - timedelta(days=n)))
    conn.close()
    publish.publish(db, tmp_path / "out")

    history = unpack(tmp_path / "out/history.db.gz", tmp_path / "h.db")
    tables = {r[0] for r in history.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert tables - {"sqlite_sequence"} == {*publish.HISTORY, "price_changes", "collector_runs"}
    # The price in force when the window starts, and everything after it.
    assert history.execute("SELECT valid_from FROM price_changes ORDER BY 1").fetchall() == [
        (before,), (recent,)]
    assert history.execute("SELECT COUNT(*) FROM trend_daily WHERE series_id = 1").fetchone()[0] == 3
    site = unpack(tmp_path / "out/current.db.gz", tmp_path / "c.db")
    with pytest.raises(sqlite3.OperationalError):
        site.execute("SELECT * FROM trend_weekly")
