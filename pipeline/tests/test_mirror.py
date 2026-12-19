"""The copy to PostgreSQL. Needs an empty test database: TEST_POSTGRES_URL=..."""
import os
from pathlib import Path

import pytest

import collector
import common
import mirror
from conftest import fuel, row

URL = os.environ.get("TEST_POSTGRES_URL")
needs_postgres = pytest.mark.skipif(not URL, reason="TEST_POSTGRES_URL is not set")


def collect(db, prices, seen):
    collector.store(db, [fuel(*(row(i, p) for i, p in prices.items()))], seen)


@pytest.fixture
def db(tmp_path):
    conn = common.connect(tmp_path / "a.db")
    collect(conn, {1: "1,589 €", 2: "1,609 €"}, "2026-12-15T13:40:35Z")
    conn.execute("INSERT INTO trend_series VALUES (1, 'national', 'Portugal', 'ALL', 2101)")
    conn.execute("INSERT INTO trend_weekly VALUES (1, '2026-12-14', 1.599, 1.589, 1.609, 2, 1)")
    conn.execute("INSERT INTO dgeg_average VALUES (2101, '2026-12-14', 1.6, NULL, 1.5, 1.7, 9)")
    return conn


@pytest.fixture
def remote():
    conn = mirror.connect(URL)
    conn.execute("DROP SCHEMA IF EXISTS atestar CASCADE")
    yield conn
    conn.close()


def test_the_password_is_put_in_place_of_the_placeholder(monkeypatch):
    psycopg = pytest.importorskip("psycopg")
    seen = {}

    def connect(url, **options):
        seen.update(options, url=url)
        raise psycopg.OperationalError("stop")
    monkeypatch.setattr(psycopg, "connect", connect)
    with pytest.raises(psycopg.OperationalError):
        mirror.connect("postgresql://postgres.abc:[YOUR-PASSWORD]@x.pooler.supabase.com:5432/postgres\n",
                       " p@ss:w/rd ")
    assert seen["url"] == "postgresql://postgres.abc@x.pooler.supabase.com:5432/postgres"
    assert seen["password"] == "p@ss:w/rd"
    assert seen["sslmode"] == "verify-full" and Path(seen["sslrootcert"]).exists()


def test_without_an_address_nothing_happens(monkeypatch, capsys):
    monkeypatch.delenv("SUPABASE_DB_URL", raising=False)
    assert mirror.main([]) == 0
    assert "nothing copied" in capsys.readouterr().out


def test_every_table_is_copied_or_left_out_on_purpose(tmp_path):
    conn = common.connect(tmp_path / "a.db")
    tables = {r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")}
    assert tables == {t.name for t in mirror.TABLES} | {
        "daily_station_price", "daily_brand_region", "trend_daily",
        "isp_rejected",  # only remembers which portarias were already reported
        "weekly_trend"}  # worked out again from news_items every run


@needs_postgres
def test_first_copy_then_only_what_is_new(db, remote):
    first = mirror.mirror(db, remote, check=True)
    assert first["price_changes"] == 2 and first["stations"] == 2
    assert not any(mirror.mirror(db, remote, check=True).values())

    collect(db, {1: "1,579 €", 2: "1,609 €"}, "2026-12-15T14:40:00Z")
    again = mirror.mirror(db, remote, check=True)
    assert again["price_changes"] == 1 and again["collector_runs"] == 1


@needs_postgres
def test_corrections_and_removals_are_copied(db, remote):
    mirror.mirror(db, remote)
    db.execute("INSERT INTO weekly_outlook VALUES ('2026-12-21', 2101, -2, 'after', 'auto', '[]', "
               "'2026-12-18T18:00:00Z')")
    db.execute("UPDATE trend_weekly SET avg_price = 1.5")
    mirror.mirror(db, remote, check=True)
    db.execute("DELETE FROM weekly_outlook")
    db.execute("DELETE FROM trend_weekly")
    mirror.mirror(db, remote, check=True)


@needs_postgres
def test_rows_missing_from_the_copy_are_sent_again(db, remote):
    collect(db, {1: "1,579 €", 2: "1,609 €"}, "2026-12-15T14:40:00Z")
    mirror.mirror(db, remote)
    remote.execute("DELETE FROM atestar.price_changes WHERE seen_at < '2026-12-15T14:00:00Z'")
    mirror.mirror(db, remote, check=True)


@needs_postgres
def test_a_shorter_log_never_replaces_the_copy(db, remote, tmp_path):
    mirror.mirror(db, remote)
    with pytest.raises(mirror.MirrorError, match="price log"):
        mirror.mirror(common.connect(tmp_path / "empty.db"), remote)
    assert mirror.count(remote, "atestar.price_changes") == 2


@needs_postgres
def test_a_failed_copy_leaves_nothing_half_done(db, remote, monkeypatch):
    mirror.mirror(db, remote)
    collect(db, {1: "1,579 €", 2: "1,609 €"}, "2026-12-15T14:40:00Z")
    remote.execute("UPDATE atestar.dgeg_average SET date = '2020-01-01', avg_price = 9")
    with pytest.raises(mirror.MirrorError, match="dgeg_average"):
        mirror.mirror(db, remote)
    assert mirror.count(remote, "atestar.price_changes") == 2


@needs_postgres
def test_the_nightly_comparison_notices_a_changed_value(db, remote):
    mirror.mirror(db, remote)
    remote.execute("UPDATE atestar.dgeg_average SET avg_price = 9")
    assert mirror.differences(db, remote) == ["dgeg_average: 1 rows missing or different, 1 unexpected"]
