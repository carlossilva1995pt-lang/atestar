"""Copy the history to PostgreSQL (Supabase), where it is kept for good.

    SUPABASE_DB_URL=... SUPABASE_DB_PASSWORD=... python mirror.py [--check]

Sends only what is new, in one transaction: either everything is copied or nothing
is. Row counts are compared every time, and every value once a night or with --check.
Without SUPABASE_DB_URL it does nothing. Needs requirements-mirror.txt.
"""
import argparse
import os
import re
import sqlite3
import sys
from collections import namedtuple
from datetime import date, datetime
from pathlib import Path

from common import DEFAULT_DB, to_iso, utc_now

HERE = Path(__file__).parent
CHECK_HOUR = 3  # UTC; reading everything back every hour would waste traffic

# `since` limits what is sent to rows from the newest one already copied, less `back`
# days. `exact` tables also lose rows there that are gone from the original.
Table = namedtuple("Table", "name keys since back exact")
TABLES = [  # parents first
    Table("fuels", "fuel", None, 0, False),
    Table("stations", "station_id", None, 0, False),
    Table("station_brands", "station_id, valid_from", None, 0, False),
    Table("price_changes", "station_id, fuel, valid_from", "seen_at", 0, False),
    Table("price_state", "station_id, fuel", None, 0, False),
    Table("trend_series", "series_id", None, 0, False),
    Table("trend_weekly", "series_id, week", "week", 14, True),
    Table("dgeg_average", "fuel, date", "date", 60, False),
    Table("collector_runs", "run_id", "seen_at", 0, False),
    Table("news_items", "url", None, 0, False),
    Table("weekly_outlook", "week, fuel", None, 0, True),
    Table("weekly_actuals", "week, fuel", None, 0, False),
    Table("outlook_weeks", "week", None, 0, False),
    Table("isp_rates", "starts", None, 0, False),
    Table("exchange_rates", "date", None, 0, False),
]


class MirrorError(Exception):
    pass


def text(value):
    """A PostgreSQL value as SQLite holds it."""
    if isinstance(value, datetime):
        return to_iso(value)
    return value.isoformat() if isinstance(value, date) else value


def columns(local, table):
    return [r[1] for r in local.execute(f"PRAGMA table_info({table.name})")]


def count(conn, name):
    return conn.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]


def send(local, remote, table, everything=False):
    """Copy the new and changed rows of one table. Returns how many were written."""
    names = columns(local, table)
    cols, target, start = ", ".join(names), f"atestar.{table.name}", None
    if table.since and not everything:
        start = text(remote.execute(
            f"SELECT MAX({table.since}) - make_interval(days => %s) FROM {target}",
            (table.back,)).fetchone()[0])
        if start and table.since != "seen_at":
            start = start[:10]  # a day, not a moment
    where, args = (f" WHERE {table.since} >= ?", (start,)) if start else ("", ())

    remote.execute(f"CREATE TEMP TABLE incoming (LIKE {target}) ON COMMIT DROP")
    with remote.cursor().copy(f"COPY incoming ({cols}) FROM STDIN") as out:
        for row in local.execute(f"SELECT {cols} FROM {table.name}{where}", args):
            out.write_row(tuple(row))
    keys = table.keys.split(", ")
    rest = [c for c in names if c not in keys]
    changed = remote.execute(
        f"INSERT INTO {target} AS t ({cols}) SELECT {cols} FROM incoming "
        f"ON CONFLICT ({table.keys}) DO UPDATE SET "
        f"{', '.join(f'{c} = excluded.{c}' for c in rest)} "
        f"WHERE ({', '.join('t.' + c for c in rest)}) IS DISTINCT FROM "
        f"({', '.join('excluded.' + c for c in rest)})").rowcount
    if table.exact:
        same = " AND ".join(f"i.{k} = t.{k}" for k in keys)
        window = f"t.{table.since} >= %s AND " if start else ""
        changed += remote.execute(
            f"DELETE FROM {target} t WHERE {window}NOT EXISTS "
            f"(SELECT 1 FROM incoming i WHERE {same})", (start,) if start else ()).rowcount
    remote.execute("DROP TABLE incoming")
    return changed


def differences(local, remote):
    """Compares every value of every table. Returns a list of sentences; empty = identical."""
    found = []
    for table in TABLES:
        cols = ", ".join(columns(local, table))
        ours = {tuple(r) for r in local.execute(f"SELECT {cols} FROM {table.name}")}
        theirs = {tuple(map(text, r)) for r in
                  remote.execute(f"SELECT {cols} FROM atestar.{table.name}")}
        if ours != theirs:
            found.append(f"{table.name}: {len(ours - theirs)} rows missing or different, "
                         f"{len(theirs - ours)} unexpected")
    return found


def mirror(local, remote, check=False):
    """Copy everything new. Returns {table: rows written}. Raises, leaving the copy as it was."""
    written = {}
    local.execute("BEGIN")  # one consistent view
    try:
        with remote.transaction():
            # Two copies at once would wait for each other halfway; queue them instead.
            remote.execute("SELECT pg_advisory_xact_lock(820261215)")
            if remote.execute("SELECT to_regclass('atestar.outlook_weeks')").fetchone()[0] is None:
                remote.execute((HERE / "postgres.sql").read_text("utf-8"))
            # The log only ever grows. If ours is shorter, the copy is the good one.
            ours, theirs = count(local, "price_changes"), count(remote, "atestar.price_changes")
            if ours < theirs:
                raise MirrorError(f"our price log has {ours} rows and the copy {theirs}; "
                                  "nothing copied")
            for table in TABLES:
                written[table.name] = send(local, remote, table)
                if count(local, table.name) != count(remote, f"atestar.{table.name}"):
                    written[table.name] += send(local, remote, table, everything=True)
                    if count(local, table.name) != count(remote, f"atestar.{table.name}"):
                        raise MirrorError(f"{table.name} does not match; nothing copied")
            if check:
                wrong = differences(local, remote)
                if wrong:
                    raise MirrorError("; ".join(wrong))
    finally:
        local.execute("ROLLBACK")
    return written


def connect(url, password=None, ca=HERE / "supabase-ca.crt"):
    """`url` is what Supabase shows, "[YOUR-PASSWORD]" included; the password comes apart."""
    import psycopg
    options = dict(connect_timeout=20, autocommit=True,
                   # Supabase's pooler may hand out another connection's session.
                   prepare_threshold=None)
    if password:
        url = re.sub(r"^(postgres(?:ql)?://[^:/@]+):.*@", r"\1@", url.strip())
        options["password"] = password.strip()
    if "supabase.co" in url:
        # Check that it really is Supabase before sending the password.
        options.update(sslmode="verify-full", sslrootcert=str(ca))
    conn = psycopg.connect(url, **options)
    conn.execute("SET statement_timeout = '120s'")
    conn.execute("SET TIME ZONE 'UTC'")
    return conn


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--db", default=DEFAULT_DB)
    p.add_argument("--check", action="store_true", help="also compare every value")
    args = p.parse_args(argv)
    url = os.environ.get("SUPABASE_DB_URL")
    if not url:
        print("No SUPABASE_DB_URL: nothing copied.")
        return 0
    import psycopg
    check = args.check or utc_now().hour == CHECK_HOUR
    local = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True, isolation_level=None)
    try:
        with connect(url, os.environ.get("SUPABASE_DB_PASSWORD")) as remote:
            written = mirror(local, remote, check)
            size = remote.execute("SELECT pg_database_size(current_database())").fetchone()[0]
    except (MirrorError, psycopg.Error) as exc:
        # ::warning:: shows it on the run's page on GitHub.
        print(f"::warning::Supabase copy failed: {' '.join(str(exc).split())}")
        return 1
    finally:
        local.close()
    print("Copied: " + (", ".join(f"{k} {v}" for k, v in written.items() if v) or "nothing new"))
    print(f"Supabase database: {size / 1e6:.0f} MB" + (". Every value matches." if check else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
