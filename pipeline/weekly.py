"""Weekly averages for the trends screen, from the daily tables.

    python weekly.py                                  this week and last week
    python weekly.py --start 2026-12-15 --end ...     every week touching a range

Weeks run Monday to Sunday in Lisbon, like the price changes.
"""
import argparse
import sys
from collections import defaultdict
from datetime import date, timedelta
from statistics import mean

from common import DEFAULT_DB, connect, lisbon_today
from daily import believable


def monday(day):
    return day - timedelta(days=day.weekday())


def spread(rows):
    """{(level, region, brand, fuel): [station rows]} for one day."""
    groups = defaultdict(list)
    for r in believable(rows):
        for level, region in (("municipality", r["municipality"]),
                              ("district", r["district"]), ("national", "Portugal")):
            for brand in (r["brand"], "ALL"):
                if region and brand:
                    groups[level, region, brand, r["fuel"]].append(r)
    return groups


def build_week(conn, start):
    """Rebuild one week. Returns its number of series, or None if it was left alone.

    The daily tables are trimmed, so a week that has since lost some of its days is
    never rebuilt: that would replace a good average with a worse one.
    """
    if start.weekday():
        raise ValueError(f"{start} is not a Monday")
    days = [(start + timedelta(days=i)).isoformat() for i in range(7)]
    by_day = defaultdict(list)
    for r in conn.execute("SELECT * FROM daily_station_price WHERE date BETWEEN ? AND ?",
                          (days[0], days[-1])):
        by_day[r["date"]].append(r)
    had = conn.execute("SELECT MAX(n_days) FROM trend_weekly WHERE week = ?",
                       (days[0],)).fetchone()[0] or 0
    if not by_day or len(by_day) < had:
        return None

    daily, weekly = [], defaultdict(list)
    for day, rows in sorted(by_day.items()):
        for key, group in spread(rows).items():
            average = round(mean(r["avg_price"] for r in group), 5)
            low, high = min(r["day_min"] for r in group), max(r["day_max"] for r in group)
            daily.append((key, day, average, low, high, len(group)))
            weekly[key].append((average, low, high, {r["station_id"] for r in group}))

    conn.execute("BEGIN IMMEDIATE")
    try:
        conn.executemany("INSERT OR IGNORE INTO trend_series (level, region, brand, fuel) "
                         "VALUES (?, ?, ?, ?)", list(weekly))
        ids = {tuple(r)[1:]: r["series_id"] for r in conn.execute(
            "SELECT series_id, level, region, brand, fuel FROM trend_series")}
        conn.execute("DELETE FROM trend_daily WHERE date BETWEEN ? AND ?", (days[0], days[-1]))
        conn.execute("DELETE FROM trend_weekly WHERE week = ?", (days[0],))
        conn.executemany("INSERT INTO trend_daily VALUES (?, ?, ?, ?, ?, ?)",
                         [(ids[key], *values) for key, *values in daily])
        conn.executemany("INSERT INTO trend_weekly VALUES (?, ?, ?, ?, ?, ?, ?)", [
            (ids[key], days[0], round(mean(d[0] for d in found), 5), min(d[1] for d in found),
             max(d[2] for d in found), len(set().union(*(d[3] for d in found))), len(found))
            for key, found in weekly.items()])
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    return len(weekly)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--db", default=DEFAULT_DB)
    p.add_argument("--start", type=date.fromisoformat)
    p.add_argument("--end", type=date.fromisoformat)
    args = p.parse_args(argv)
    if bool(args.start) != bool(args.end):
        p.error("--start and --end go together")
    end = args.end or lisbon_today()
    week = monday(args.start or end - timedelta(days=7))
    conn = connect(args.db)
    while week <= end:
        n = build_week(conn, week)
        print(f"week of {week}: " + ("left alone, not enough daily data" if n is None
                                     else f"{n} series"))
        week += timedelta(days=7)
    return 0


if __name__ == "__main__":
    sys.exit(main())
