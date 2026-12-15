import gzip
import sqlite3
from datetime import timedelta

import pytest

import common
import daily
import publish
from conftest import ingest, row


def unpack(path, target):
    target.write_bytes(gzip.decompress(path.read_bytes()))
    return sqlite3.connect(target)


def test_publish_keeps_the_log_and_trims_old_days(tmp_path):
    db = tmp_path / "a.db"
    conn = common.connect(db)
    today = common.lisbon_today()
    old, recent = today - timedelta(days=20), today - timedelta(days=1)
    seen = common.to_iso(common.day_bounds(old)[0] + timedelta(hours=10))
    ingest(conn, seen, row(updated=None))
    ingest(conn, common.to_iso(common.day_bounds(recent)[0] + timedelta(hours=1)), row(updated=None))
    for day in (old, recent):
        daily.build_day(conn, day)
    conn.close()

    publish.publish(db, tmp_path / "out", previous=db)
    full = unpack(tmp_path / "out/atestar.db.gz", tmp_path / "full.db")
    assert full.execute("SELECT COUNT(*) FROM price_changes").fetchone()[0] == 1
    assert full.execute("SELECT date FROM daily_station_price").fetchall() == [(recent.isoformat(),)]
    site = unpack(tmp_path / "out/current.db.gz", tmp_path / "site.db")
    assert site.execute("SELECT COUNT(*) FROM current_prices").fetchone()[0] == 1
    # A trimmed day can be rebuilt from the log.
    again = common.connect(tmp_path / "full.db")
    assert daily.build_day(again, old) == 1


def test_a_shorter_log_is_never_published(tmp_path):
    full, empty = tmp_path / "full.db", tmp_path / "empty.db"
    conn = common.connect(full)
    ingest(conn, "2026-12-10T10:07:00Z", row())
    common.connect(empty)
    with pytest.raises(RuntimeError):
        publish.publish(empty, tmp_path / "out", previous=full)
    assert not (tmp_path / "out").exists()
