"""Pack the database for storage on the repository's `data` branch.

    python publish.py --out DIR [--previous old.db]

Writes three files:
  atestar.db.gz  everything that cannot be recreated, plus the last two weeks of the
                 daily tables (older days can be rebuilt with daily.py)
  current.db.gz  only today's prices, so the site loads quickly
  history.db.gz  what the trends screen needs; the site fetches it when asked for
"""
import argparse
import gzip
import shutil
import sqlite3
import sys
import tempfile
from datetime import timedelta
from pathlib import Path

from common import DEFAULT_DB, day_bounds, lisbon_today, to_iso

KEEP_DAYS = 14  # weekly.py rebuilds last week from these
TREND_DAYS = 100  # daily averages and station prices on the trends screen
HISTORY = ("trend_series", "trend_daily", "trend_weekly", "dgeg_average")
SITE_DROPS = ("daily_brand_region", "daily_station_price", "price_changes", "station_brands",
              "trend_daily", "trend_weekly", "trend_series", "dgeg_average",
              # The site shows only the direction (weekly_trend), not the figures.
              "news_items", "weekly_outlook", "weekly_actuals", "outlook_weeks")


def count_changes(path):
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        return conn.execute("SELECT COUNT(*) FROM price_changes").fetchone()[0]
    finally:
        conn.close()


def copy(source, target):
    """Consistent copy of a live database, as a single file."""
    a, b = sqlite3.connect(str(source)), sqlite3.connect(str(target))
    a.backup(b)
    a.close()
    b.execute("PRAGMA journal_mode=DELETE")
    return b


def pack(conn, path, out):
    conn.commit()
    conn.execute("VACUUM")
    if conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
        raise RuntimeError(f"{path} is damaged")
    conn.close()
    with open(path, "rb") as source, gzip.open(out, "wb", 9) as target:
        shutil.copyfileobj(source, target)


def publish(db, out, previous=None):
    # The log only ever grows. If it shrank, something went wrong: keep the old one.
    if previous and count_changes(db) < count_changes(previous):
        raise RuntimeError("the price log is shorter than before; nothing published")
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    cutoff = (lisbon_today() - timedelta(days=KEEP_DAYS)).isoformat()
    trends_from = lisbon_today() - timedelta(days=TREND_DAYS)
    with tempfile.TemporaryDirectory() as tmp:
        full = Path(tmp) / "full.db"
        conn = copy(db, full)
        for table in ("daily_station_price", "daily_brand_region"):
            conn.execute(f"DELETE FROM {table} WHERE date < ?", (cutoff,))
        conn.execute("DELETE FROM trend_daily WHERE date < ?", (trends_from.isoformat(),))
        pack(conn, full, out / "atestar.db.gz")
        site = Path(tmp) / "site.db"
        conn = copy(full, site)
        for table in SITE_DROPS:
            conn.execute(f"DROP TABLE {table}")
        pack(conn, site, out / "current.db.gz")
        history = Path(tmp) / "history.db"
        conn = copy(full, history)
        keep_history(conn, to_iso(day_bounds(trends_from)[0]))
        pack(conn, history, out / "history.db.gz")


def keep_history(conn, since):
    """Only the trend tables, and each station's price from `since` on."""
    conn.execute("DELETE FROM price_changes WHERE valid_from < ? AND valid_from < (SELECT "
                 "MAX(p.valid_from) FROM price_changes p WHERE p.station_id = "
                 "price_changes.station_id AND p.fuel = price_changes.fuel AND "
                 "p.valid_from <= ?)", (since, since))
    conn.execute("DROP VIEW IF EXISTS current_prices")
    for (table,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' "
                                 "AND name NOT LIKE 'sqlite_%'").fetchall():
        if table not in (*HISTORY, "price_changes", "collector_runs"):
            conn.execute(f"DROP TABLE {table}")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--db", default=DEFAULT_DB)
    p.add_argument("--out", required=True)
    p.add_argument("--previous", help="the database before this run, as a safety check")
    args = p.parse_args(argv)
    publish(args.db, args.out, args.previous)
    for file in sorted(Path(args.out).glob("*.gz")):
        print(f"{file.name}: {file.stat().st_size / 1e6:.2f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
