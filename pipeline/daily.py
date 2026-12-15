"""Nightly job: build the daily tables from the price change log.

    python daily.py                      yesterday (Lisbon)
    python daily.py --days 3             the last 3 complete days
    python daily.py --days 3 --today     the same, plus today so far
    python daily.py --date 2026-12-15    one day; today is computed up to now
    python daily.py --start A --end B    a range
"""
import argparse
import sys
from collections import defaultdict
from datetime import date, timedelta
from statistics import mean, median

from common import (DEFAULT_DB, LISBON, connect, day_bounds, from_iso, lisbon_today,
                    to_iso, utc_now)


def summarise(previous, changes, start, end):
    """Daily figures for one station x fuel, or None if it had no price that day.

    previous: last (price, valid_from) before `start`, or None if never seen.
    changes:  [(price, valid_from)] with start <= valid_from < end, in order.
    A change at exactly `start` counts as a change, but the old price gets no weight.
    """
    points = ([(previous[0], start)] if previous else []) + [
        (price, from_iso(at)) for price, at in changes]
    seconds = weighted = 0.0
    prices, n_changes, last_price = [], 0, None
    for i, (price, at) in enumerate(points):
        if price is None:  # not sold from here on
            continue
        until = points[i + 1][1] if i + 1 < len(points) else end
        span = (until - at).total_seconds()
        seconds += span
        weighted += price * span
        if span:
            prices.append(price)
        if last_price is not None and price != last_price:
            n_changes += 1
        last_price = price
    if not seconds:
        return None
    return dict(avg_price=round(weighted / seconds, 5), closing_price=points[-1][0],
                day_min=min(prices), day_max=max(prices), n_changes=n_changes)


def brands_on(conn, end_iso):
    """Brand in force at the end of the day; the earliest known one before that."""
    brands = {}
    for r in conn.execute("SELECT * FROM station_brands ORDER BY station_id, valid_from"):
        if r["station_id"] not in brands or r["valid_from"] < end_iso:
            brands[r["station_id"]] = r["brand"]
    return brands


def build_day(conn, day, now=None):
    """Delete and rebuild one Lisbon day. Returns the number of station rows."""
    start, end = day_bounds(day)
    end = min(end, now or utc_now())
    if end <= start:
        raise ValueError(f"{day} has not started yet")
    start_iso, end_iso = to_iso(start), to_iso(end)

    conn.execute("BEGIN IMMEDIATE")
    try:
        for table in ("daily_station_price", "daily_brand_region"):
            conn.execute(f"DELETE FROM {table} WHERE date = ?", (day.isoformat(),))

        stations = {r["station_id"]: r for r in conn.execute(
            "SELECT station_id, municipality, district FROM stations "
            "WHERE last_seen >= ?", (start_iso,))}
        previous = {(r["station_id"], r["fuel"]): (r["price"], r["valid_from"])
                    for r in conn.execute(
            "SELECT p.* FROM price_changes p JOIN (SELECT station_id, fuel, "
            "MAX(valid_from) AS valid_from FROM price_changes WHERE valid_from < ? "
            "GROUP BY station_id, fuel) USING (station_id, fuel, valid_from)", (start_iso,))}
        changes = defaultdict(list)
        for r in conn.execute("SELECT * FROM price_changes WHERE valid_from >= ? AND "
                              "valid_from < ? ORDER BY valid_from", (start_iso, end_iso)):
            changes[r["station_id"], r["fuel"]].append((r["price"], r["valid_from"]))

        brands, rows = brands_on(conn, end_iso), []
        for key in sorted(previous.keys() | changes.keys()):
            station = stations.get(key[0])
            figures = station and summarise(previous.get(key), changes.get(key, []), start, end)
            if figures:
                rows.append(dict(date=day.isoformat(), station_id=key[0], fuel=key[1],
                                 **figures, brand=brands.get(key[0]),
                                 municipality=station["municipality"],
                                 district=station["district"]))
        insert(conn, "daily_station_price", rows)
        insert(conn, "daily_brand_region", aggregate(day, rows))
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    return len(rows)


# The portal's rule (backend/data.py): a price this far from the national median is
# almost certainly a typo at the source, so it stays out of every average.
SUSPECT_SHARE, SUSPECT_MIN_STATIONS = 0.25, 30


def believable(rows):
    """One day's station rows without those whose price was suspect at any time."""
    by_fuel = defaultdict(list)
    for r in rows:
        by_fuel[r["fuel"]].append(r)
    good = []
    for group in by_fuel.values():
        if len(group) >= SUSPECT_MIN_STATIONS:
            middle = median(r["avg_price"] for r in group)
            group = [r for r in group if all(abs(r[k] / middle - 1) <= SUSPECT_SHARE
                                             for k in ("day_min", "day_max"))]
        good += group
    return good


def aggregate(day, rows):
    groups = defaultdict(list)
    for r in believable(rows):
        for level, region in (("municipality", r["municipality"]),
                              ("district", r["district"]), ("national", "Portugal")):
            for brand in (r["brand"], "ALL"):
                if region and brand:
                    groups[level, region, brand, r["fuel"]].append(r["avg_price"])
    return [dict(date=day.isoformat(), level=level, region=region, brand=brand, fuel=fuel,
                 avg_price=round(mean(v), 5), median_price=round(median(v), 5),
                 min_price=min(v), max_price=max(v), n_stations=len(v))
            for (level, region, brand, fuel), v in groups.items()]


def insert(conn, table, rows):
    if rows:
        columns = list(rows[0])
        conn.executemany(f"INSERT INTO {table} ({', '.join(columns)}) "
                         f"VALUES ({', '.join('?' * len(columns))})",
                         [list(r.values()) for r in rows])


def history_start(conn):
    """Lisbon day of the first successful collector run, or None."""
    first = conn.execute("SELECT MIN(seen_at) FROM collector_runs "
                         "WHERE status != 'error'").fetchone()[0]
    return first and from_iso(first).astimezone(LISBON).date()


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--db", default=DEFAULT_DB)
    p.add_argument("--date", type=date.fromisoformat)
    p.add_argument("--days", type=int, help="rebuild the last N complete days")
    p.add_argument("--today", action="store_true", help="with --days: also today so far")
    p.add_argument("--start", type=date.fromisoformat)
    p.add_argument("--end", type=date.fromisoformat)
    args = p.parse_args(argv)
    if bool(args.start) != bool(args.end):
        p.error("--start and --end go together")
    if sum(map(bool, (args.date, args.days, args.start))) > 1:
        p.error("use only one of --date, --days and --start/--end")

    if args.today and not args.days:
        p.error("--today goes with --days")

    yesterday = lisbon_today() - timedelta(days=1)
    if args.start:
        start, end = args.start, args.end
    elif args.days:
        start = yesterday - timedelta(days=args.days - 1)
        end = lisbon_today() if args.today else yesterday
    else:
        start = end = args.date or yesterday
    if start > end or end > lisbon_today():
        p.error("the range must run forwards and end today at the latest")

    conn = connect(args.db)
    first = history_start(conn)
    if first is None:
        print("No collector runs yet, nothing to build.", file=sys.stderr)
        return 1
    # Before the first run we only know prices that happened to survive until it,
    # so averages for those days would be biased.
    if start < first:
        print(f"History starts on {first}; earlier days are skipped.")
        start = first
    while start <= end:
        print(f"{start}: {build_day(conn, start)} station x fuel rows")
        start += timedelta(days=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
