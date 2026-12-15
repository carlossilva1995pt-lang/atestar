"""Trends: weekly and daily averages, and one station against its municipality.

Reads the trend tables built by pipeline/weekly.py and dgeg_average.py. Changes are
always in cents, worked out from prices rounded to three decimals, so that the
numbers on the page add up.
"""
import sqlite3
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from statistics import mean

from .data import LISBON, Data, RemoteData, parse_utc

WEEKS = {"4w": 4, "3m": 13, "1y": 52, "all": None}
DAILY_PERIODS = ("4w", "3m")  # daily averages are kept online for 100 days
MAX_BRANDS = 5


class History:
    """Opens the database that holds the trend tables: a file, or a download."""

    def __init__(self, source):
        self.source = source

    def open(self):
        """A read-only connection, or None when there is no history yet."""
        try:
            conn = self.source.connect()
            conn.execute("SELECT 1 FROM trend_weekly LIMIT 1")
            return conn
        except sqlite3.OperationalError:
            return None


def local_history(path):
    return History(Data(path))


def remote_history(url, folder=None):
    return History(RemoteData(url, folder, timeout=30))


def monday(day):
    return day - timedelta(days=day.weekday())


def cents(new, old):
    return round((round(new, 3) - round(old, 3)) * 100, 1)


def own_since(conn):
    first = conn.execute("SELECT MIN(seen_at) FROM collector_runs "
                         "WHERE status != 'error'").fetchone()[0]
    return first and parse_utc(first).astimezone(LISBON).date().isoformat()


def own_points(conn, level, region, brand, fuel, start, weekly):
    table, when, days = ("trend_weekly", "week", "n_days") if weekly else ("trend_daily", "date", "1")
    return [dict(zip(("date", "average", "low", "high", "n_stations", "n_days"), r))
            for r in conn.execute(
        f"SELECT {when}, avg_price, low, high, n_stations, {days} FROM {table} "
        f"JOIN trend_series USING (series_id) WHERE level = ? AND region = ? AND brand = ? "
        f"AND fuel = ? AND {when} >= ? ORDER BY {when}", (level, region, brand, fuel, start))]


def dgeg_points(conn, fuel, start, weekly):
    rows = conn.execute("SELECT date, avg_price, low, high, n_stations FROM dgeg_average "
                        "WHERE fuel = ? AND date >= ? ORDER BY date", (fuel, start)).fetchall()
    groups = defaultdict(list)
    for r in rows:
        day = date.fromisoformat(r[0])
        groups[(monday(day) if weekly else day).isoformat()].append(r)

    def known(values, pick):
        return pick([v for v in values if v is not None], default=None)
    return [dict(date=key, average=round(mean(r[1] for r in g), 5), low=known([r[2] for r in g], min),
                 high=known([r[3] for r in g], max), n_stations=known([r[4] for r in g], max),
                 n_days=len(g)) for key, g in groups.items()]


def with_changes(points, start, step):
    """Adds the change from the point just before, and drops the ones before `start`."""
    previous = None
    for p in points:
        follows = previous and date.fromisoformat(p["date"]) - date.fromisoformat(previous["date"]) == step
        p["change_cents"] = cents(p["average"], previous["average"]) if follows else None
        previous = p
    return [p for p in points if p["date"] >= start]


def trends(conn, level, region, brands, fuel, period, granularity, source, now):
    weekly = granularity == "week"
    step = timedelta(days=7 if weekly else 1)
    this_week = monday(now.astimezone(LISBON).date())
    n = WEEKS[period]
    start = date(2000, 1, 3) if n is None else this_week - timedelta(weeks=n - 1)
    # One point more, for the first change; and always enough for the two-week summary.
    first = min(start - step, this_week - timedelta(weeks=2)).isoformat()

    def points(brand, weeks=weekly):
        return dgeg_points(conn, fuel, first, weeks) if source == "dgeg" \
            else own_points(conn, level, region, brand, fuel, first, weeks)

    def one(brand):
        weeks = with_changes(points(brand, True), "", timedelta(days=7))
        line = [dict(p) for p in weeks if p["date"] >= start.isoformat()] if weekly \
            else with_changes(points(brand), start.isoformat(), step)
        latest = weeks[-1] if weeks else None
        before = weeks[-2] if len(weeks) > 1 and latest["change_cents"] is not None else None
        return dict(brand=brand, points=line, latest=latest, previous=before)

    series = [one(b) for b in brands or ["ALL"]]
    compare = {}
    if source == "own":
        week = max((s["latest"]["date"] for s in series if s["latest"]), default=None)

        def average(level, region):
            found = week and conn.execute(
                "SELECT avg_price FROM trend_weekly JOIN trend_series USING (series_id) WHERE week = ? "
                "AND level = ? AND region = ? AND brand = 'ALL' AND fuel = ?",
                (week, level, region, fuel)).fetchone()
            return found and found[0]
        compare = dict(region=average(level, region), national=average("national", "Portugal"))
        for s in series:
            s["vs_region_cents"] = s["latest"] and compare["region"] and \
                cents(s["latest"]["average"], compare["region"])
            s["vs_national_cents"] = s["latest"] and compare["national"] and \
                cents(s["latest"]["average"], compare["national"])
        since = own_since(conn)
    else:
        since = conn.execute("SELECT MIN(date) FROM dgeg_average WHERE fuel = ?",
                             (fuel,)).fetchone()[0]
    return dict(level=level, region=region, fuel=fuel, period=period, granularity=granularity,
                source=source, since=since, this_week=this_week.isoformat(), series=series,
                averages=compare, brands=region_brands(conn, level, region, fuel),
                dgeg_available=level == "national" and conn.execute(
                    "SELECT 1 FROM dgeg_average WHERE fuel = ? LIMIT 1", (fuel,)).fetchone() is not None)


def region_brands(conn, level, region, fuel):
    """Brands to compare, the ones with most stations first."""
    return [dict(brand=r[0], n_stations=r[1]) for r in conn.execute(
        "SELECT brand, n_stations FROM trend_series JOIN trend_weekly USING (series_id) "
        "WHERE level = ? AND region = ? AND fuel = ? AND brand != 'ALL' AND week = "
        "(SELECT MAX(week) FROM trend_weekly) ORDER BY n_stations DESC, brand", (level, region, fuel))]


# --- one station ----------------------------------------------------------

def midnight(day):
    return datetime(day.year, day.month, day.day, tzinfo=LISBON).astimezone(timezone.utc)


def daily_prices(changes, first, now):
    """{Lisbon day: time-weighted price}, the same sum as pipeline/daily.py.

    changes: [(price or None, time)] in order. Days without a price are left out.
    """
    result, day, last = {}, first, now.astimezone(LISBON).date()
    while day <= last:
        start, end = midnight(day), min(midnight(day + timedelta(days=1)), now)
        seconds = total = 0.0
        for i, (price, at) in enumerate(changes):
            until = changes[i + 1][1] if i + 1 < len(changes) else end
            span = (min(until, end) - max(at, start)).total_seconds()
            if price is not None and span > 0:
                seconds += span
                total += price * span
        if seconds:
            result[day.isoformat()] = round(total / seconds, 5)
        day += timedelta(days=1)
    return result


def station_trend(conn, station_id, municipality, fuel, days, now):
    since = own_since(conn)
    if since is None:
        return None
    today = now.astimezone(LISBON).date()
    first = max(today - timedelta(days=days - 1), date.fromisoformat(since))
    changes = [(r[0], parse_utc(r[1])) for r in conn.execute(
        "SELECT price, valid_from FROM price_changes WHERE station_id = ? AND fuel = ? "
        "ORDER BY valid_from", (station_id, fuel))]
    own = daily_prices(changes, first, now)
    around = {p["date"]: p for p in own_points(conn, "municipality", municipality, "ALL", fuel,
                                               first.isoformat(), False)}
    points = [dict(date=d, price=own.get(d), municipality=around[d]["average"] if d in around else None)
              for d in sorted(own.keys() | around.keys())]
    both = [p for p in points if p["price"] is not None and p["municipality"] is not None]
    return dict(station_id=station_id, fuel=fuel, days=days, since=since, municipality=municipality,
                n_days=len(both), n_stations=max((p["n_stations"] for p in around.values()), default=0),
                difference_cents=round(mean(p["price"] - p["municipality"] for p in both) * 100, 1)
                if both else None, points=points)
