"""Daily job: copy DGEG's own national average price, which goes back to 2015.

    python dgeg_average.py            only what is missing; nothing once yesterday is in
    python dgeg_average.py --all      the whole history again

It is weighted by litres sold, so it differs from our averages and is always shown
as a separate series. Prices in it are DGEG's, before and after discounts.
"""
import argparse
import sys
from datetime import date, timedelta

from common import DEFAULT_DB, DgegClient, DgegError, connect, lisbon_today, parse_price

FUELS = [2101, 2105, 3201, 3205, 3400, 3405, 1120]
FIRST_DAY = date(2015, 6, 1)  # before this only a handful of stations were counted
OVERLAP = timedelta(days=14)  # recent days can still be corrected


def parse(row):
    """DGEG row -> our columns after `fuel`, or None if it has no usable price."""
    average = parse_price(row.get("PrecoMedioSDesc"))
    try:
        day = date.fromisoformat(row.get("Data"))
    except (TypeError, ValueError):
        return None
    if average is None or day < FIRST_DAY:
        return None
    return (day.isoformat(), average, parse_price(row.get("PrecoMedio")),
            parse_price(row.get("PrecoMin")), parse_price(row.get("PrecoMax")),
            row.get("NumPostos"))


def update(conn, client, today, everything=False):
    """Fetch what is missing, one request per fuel. Returns the number of rows read."""
    total = 0
    for fuel in FUELS:
        last = conn.execute("SELECT MAX(date) FROM dgeg_average WHERE fuel = ?",
                            (fuel,)).fetchone()[0]
        if last and not everything and last >= (today - timedelta(days=1)).isoformat():
            continue
        start = FIRST_DAY if everything or not last else date.fromisoformat(last) - OVERLAP
        rows = client.get("PMD", idsTiposComb=fuel, dataIni=start, dataFim=today,
                          qtdPorPagina=99_999, pagina=1, orderDesc=1) or []
        found = [r for r in map(parse, rows) if r]
        conn.execute("BEGIN IMMEDIATE")
        conn.executemany("INSERT OR REPLACE INTO dgeg_average VALUES (?, ?, ?, ?, ?, ?, ?)",
                         [(fuel, *r) for r in found])
        conn.execute("COMMIT")
        total += len(found)
    return total


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--db", default=DEFAULT_DB)
    p.add_argument("--all", action="store_true")
    args = p.parse_args(argv)
    try:
        print(f"DGEG averages: {update(connect(args.db), DgegClient(), lisbon_today(), args.all)} rows")
    except DgegError as exc:
        print(f"DGEG averages failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
