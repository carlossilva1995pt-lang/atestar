"""Pack the database for storage on the repository's `data` branch.

    python publish.py --out DIR [--previous old.db]

Writes two files:
  atestar.db.gz  everything that cannot be recreated, plus the last week of the
                 daily tables (older days can be rebuilt with daily.py)
  current.db.gz  only what the site needs, so it loads quickly
"""
import argparse
import gzip
import shutil
import sqlite3
import sys
import tempfile
from datetime import timedelta
from pathlib import Path

from common import DEFAULT_DB, lisbon_today

KEEP_DAYS = 7
SITE_DROPS = ("daily_brand_region", "daily_station_price", "price_changes", "station_brands")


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
    with tempfile.TemporaryDirectory() as tmp:
        full = Path(tmp) / "full.db"
        conn = copy(db, full)
        for table in ("daily_station_price", "daily_brand_region"):
            conn.execute(f"DELETE FROM {table} WHERE date < ?", (cutoff,))
        pack(conn, full, out / "atestar.db.gz")
        site = Path(tmp) / "site.db"
        conn = copy(full, site)
        for table in SITE_DROPS:
            conn.execute(f"DROP TABLE {table}")
        pack(conn, site, out / "current.db.gz")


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
