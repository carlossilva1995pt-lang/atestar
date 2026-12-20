"""Current prices, held in memory and reloaded after each collector run.

The whole country is about 3,200 stations and 14,000 prices, so one snapshot in
memory answers every fuel question without touching DGEG or re-querying SQLite.
"""
import gzip
import json
import logging
import os
import re
import sqlite3
import tempfile
import threading
import time
import urllib.error
import urllib.request
import zlib
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from statistics import mean, median
from typing import Optional
from zoneinfo import ZoneInfo

import numpy as np

from .config import USER_AGENT

log = logging.getLogger("atestar.data")

LISBON = ZoneInfo("Europe/Lisbon")
STALE_AFTER = timedelta(days=7)
DATA_DELAYED_AFTER = timedelta(hours=3)

# A price this far from the national median is almost certainly a typo at the
# source. It is shown unaltered with a warning, but never used as an answer or in
# an average. Fuels sold at few stations have no reliable median.
SUSPECT_SHARE, SUSPECT_MIN_STATIONS = 0.25, 30

MAIN_FUELS = [2101, 2105, 3201, 3205, 3400, 3405, 1120]
# The same fuel without / with additives.
COUNTERPART = {2101: 2105, 2105: 2101, 3201: 3205, 3205: 3201, 3400: 3405, 3405: 3400}

EARTH_KM = 6371.0088


def parse_utc(text):
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def haversine_km(lat, lon, lats, lons):
    """Distance from one point to arrays of points."""
    lat1, lon1, lat2, lon2 = map(np.radians, (lat, lon, lats, lons))
    a = np.sin((lat2 - lat1) / 2) ** 2 + \
        np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    return 2 * EARTH_KM * np.arcsin(np.sqrt(a))


_HOURS = re.compile(r"(\d{1,2}):(\d{2})\s*-\s*(\d{1,2}):(\d{2})")


def open_now(hours, now):
    """True, False, or None when the published hours do not settle it."""
    local = now.astimezone(LISBON)
    text = hours.get({5: "saturday", 6: "sunday"}.get(local.weekday(), "weekday")) or ""
    if "24 horas" in text.lower():
        return True
    match = _HOURS.fullmatch(text.strip())
    if not match:
        return None
    h1, m1, h2, m2 = map(int, match.groups())
    start, end, t = h1 * 60 + m1, h2 * 60 + m2, local.hour * 60 + local.minute
    if start == end:
        return None  # "00:00-00:00" could mean all day or closed
    return start <= t < end if start < end else t >= start or t < end


@dataclass
class Price:
    price: float
    valid_from: str
    updated_at: Optional[str]
    suspect: bool = False


@dataclass
class Station:
    id: int
    name: str
    brand: str
    type: Optional[str]
    address: Optional[str]
    locality: Optional[str]
    municipality: Optional[str]
    district: Optional[str]
    lat: Optional[float]
    lon: Optional[float]
    direction: Optional[str]
    hours: dict
    services: list
    payments: list = field(default_factory=list)
    prices: dict = field(default_factory=dict)

    @property
    def on_motorway(self):
        """DGEG's station type, plus addresses like 'A1 - Km 204' it mislabels."""
        return self.type == "Auto-estrada" or bool(
            re.match(r"(IP ?\d+ ?/ ?)?A ?\d{1,2}\b.*\bkm\b", self.address or "", re.I))


class Snapshot:
    """Everything the portal shows, as of one collector run."""

    def __init__(self, conn, run):
        self.run = run
        self.fuels = {r["fuel"]: dict(id=r["fuel"], name=r["name"], unit=r["unit"])
                      for r in conn.execute("SELECT * FROM fuels")}
        self.stations = {}
        for r in conn.execute("SELECT * FROM stations"):
            self.stations[r["station_id"]] = Station(
                r["station_id"], r["name"] or "Posto sem nome", r["brand"] or "Sem marca",
                r["station_type"], r["address"], r["locality"], r["municipality"],
                r["district"], r["latitude"], r["longitude"], r["direction"],
                {k: r[f"hours_{k}"] for k in ("weekday", "saturday", "sunday", "holiday")},
                json.loads(r["services"] or "[]"),
                # Older databases have no payment methods.
                json.loads(r["payment_methods"] or "[]") if "payment_methods" in r.keys() else [])
        for r in conn.execute("SELECT * FROM current_prices"):
            self.stations[r["station_id"]].prices[r["fuel"]] = Price(
                r["price"], r["valid_from"], r["dgeg_updated_at"])
        # Tax rates read from the Diário da República; a database from before them has none.
        self.isp_rates, self.eurusd = [], None
        try:
            self.isp_rates = [dict(r) for r in conn.execute("SELECT * FROM isp_rates ORDER BY starts")]
            row = conn.execute("SELECT date, usd FROM exchange_rates ORDER BY date DESC LIMIT 1").fetchone()
            self.eurusd = row and dict(date=row["date"], rate=row["usd"])
        except sqlite3.OperationalError:
            pass
        # Whether the news expects prices to go up or down next Monday.
        self.trends = []
        try:
            self.trends = [dict(r, sources=json.loads(r["sources"])) for r in conn.execute(
                "SELECT * FROM weekly_trend ORDER BY week, fuel")]
        except sqlite3.OperationalError:
            pass
        # Closed stations have no current price left.
        self.stations = {k: s for k, s in self.stations.items() if s.prices}

        self.by_fuel = {f: [s for s in self.stations.values() if f in s.prices]
                        for f in self.fuels}
        for fuel, sellers in self.by_fuel.items():
            if len(sellers) < SUSPECT_MIN_STATIONS:
                continue
            middle = median(s.prices[fuel].price for s in sellers)
            for s in sellers:
                p = s.prices[fuel]
                p.suspect = abs(p.price / middle - 1) > SUSPECT_SHARE

    def located(self, fuel):
        """Stations selling `fuel` with usable coordinates, and their positions."""
        found = [s for s in self.by_fuel.get(fuel, []) if s.lat is not None]
        return found, np.array([s.lat for s in found]), np.array([s.lon for s in found])


class Data:
    def __init__(self, path):
        self.path, self._lock, self._snapshot = path, threading.Lock(), None
        self._version = None

    def _connect(self):
        conn = sqlite3.connect(f"file:{self.path}?mode=ro", uri=True, timeout=10)
        conn.row_factory = sqlite3.Row
        return conn

    def connect(self):
        with self._lock:  # so a download cannot swap the file in between
            conn = self._connect()
            conn.execute("SELECT 1 FROM sqlite_master")  # opens the file now
            return conn

    def snapshot(self):
        """The latest snapshot, or None if the collector has never run."""
        with self._lock:
            try:
                conn = self._connect()
            except sqlite3.OperationalError:
                return self._snapshot
            try:
                conn.execute("BEGIN")  # one consistent view of all tables
                run = conn.execute("SELECT * FROM collector_runs WHERE status != 'error' "
                                   "ORDER BY run_id DESC LIMIT 1").fetchone()
                if run is None:
                    return self._snapshot
                details = conn.execute("SELECT MAX(details_updated_at) FROM stations").fetchone()[0]
                # Enrichment updates one station a second; pick it up hourly.
                version = (run["run_id"], (details or "")[:13])
                if version != self._version:
                    self._snapshot, self._version = Snapshot(conn, dict(run)), version
            except sqlite3.OperationalError:
                if self._snapshot is None:
                    raise
            finally:
                conn.close()
            return self._snapshot


class RemoteData(Data):
    """Prices downloaded from a URL: the hourly job's `current.db.gz`.

    Checked at most every five minutes. If a download fails, the prices already
    loaded stay in use and the site's own "delayed" warning covers the rest.
    """
    CHECK_EVERY, RETRY_AFTER = 300, 30

    def __init__(self, url, folder=None, clock=time.monotonic, timeout=10):
        self.url, self.clock, self.timeout = url, clock, timeout
        self._folder = folder or tempfile.mkdtemp(prefix="atestar-")
        self._etag, self._next, self._n, self._download = None, 0.0, 0, threading.Lock()
        super().__init__(os.path.join(self._folder, "none.db"))

    def _keep_fresh(self):
        # One request downloads. The others use the prices already loaded, and only
        # wait when there are none yet.
        if not self._download.acquire(blocking=self._n == 0):
            return
        try:
            if self.clock() >= self._next:
                ok = self._refresh()
                self._next = self.clock() + (self.CHECK_EVERY if ok else self.RETRY_AFTER)
        finally:
            self._download.release()

    def connect(self):
        self._keep_fresh()
        return super().connect()

    def snapshot(self):
        self._keep_fresh()
        return super().snapshot()

    def _refresh(self):
        request = urllib.request.Request(self.url, headers={"User-Agent": USER_AGENT})
        if self._etag:
            request.add_header("If-None-Match", self._etag)
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                content, etag = gzip.decompress(response.read()), response.headers.get("ETag")
        except urllib.error.HTTPError as exc:
            if exc.code == 304:
                return True
            log.warning("price download failed: HTTP %s", exc.code)
            return False
        except (OSError, EOFError, zlib.error) as exc:
            log.warning("price download failed: %s", exc)
            return False
        # A new file each time: a request may still be reading the old one.
        self._n += 1
        old, path = self.path, os.path.join(self._folder, f"prices-{self._n}.db")
        with open(path, "wb") as out:
            out.write(content)
        with self._lock:
            self.path, self._etag = path, etag
        if os.path.exists(old):
            os.remove(old)
        return True


# --- JSON shapes ----------------------------------------------------------

def price_json(p, now):
    age = now - parse_utc(p.updated_at) if p.updated_at else None
    return dict(price=p.price, updated_at=p.updated_at, suspect=p.suspect,
                stale=age is None or age > STALE_AFTER)


def station_json(s, fuel, now, **extra):
    return dict(
        id=s.id, name=s.name, brand=s.brand, address=s.address, locality=s.locality,
        municipality=s.municipality, lat=s.lat, lon=s.lon, on_motorway=s.on_motorway,
        hours=s.hours if any(s.hours.values()) else None, open_now=open_now(s.hours, now),
        services=s.services, payments=s.payments, **price_json(s.prices[fuel], now),
        fuels=[dict(id=f, price=p.price, suspect=p.suspect) for f, p in sorted(s.prices.items())],
        **extra)


# --- screen A -------------------------------------------------------------

def regions(snap):
    municipalities = {(s.municipality, s.district) for s in snap.stations.values()
                      if s.municipality and s.district}
    return [dict(level="national", region="Portugal", district=None)] + \
        [dict(level="district", region=d, district=None)
         for d in sorted({d for _, d in municipalities})] + \
        [dict(level="municipality", region=m, district=d) for m, d in sorted(municipalities)]


def in_region(s, level, region):
    return level == "national" or getattr(s, level) == region


def region_summary(snap, level, region, fuel, now):
    sellers = [s for s in snap.by_fuel[fuel] if in_region(s, level, region)]
    good = sorted((s for s in sellers if not s.prices[fuel].suspect),
                  key=lambda s: (s.prices[fuel].price, s.name))
    result = dict(level=level, region=region, fuel=fuel, n_stations=len(good), average=None,
                  cheapest=None, most_expensive=None, brands=[],
                  suspect=[station_json(s, fuel, now) for s in sellers if s.prices[fuel].suspect])
    other = COUNTERPART.get(fuel)
    others = [s.prices[other].price for s in snap.by_fuel.get(other, [])
              if in_region(s, level, region) and not s.prices[other].suspect]
    result["counterpart"] = others and dict(fuel=other, average=round(mean(others), 4),
                                            n_stations=len(others)) or None
    if not good:
        return result

    def average(group):
        return round(mean(s.prices[fuel].price for s in group), 4)
    brands = {}
    for s in good:
        brands.setdefault(s.brand, []).append(s)
    result.update(
        average=average(good), cheapest=station_json(good[0], fuel, now),
        most_expensive=station_json(good[-1], fuel, now),
        brands=sorted((dict(brand=b, average=average(g), n_stations=len(g),
                            cheapest=station_json(g[0], fuel, now),
                            most_expensive=station_json(g[-1], fuel, now))
                       for b, g in brands.items()), key=lambda b: (-b["average"], b["brand"])))
    return result


# --- map -------------------------------------------------------------------

def price_map(snap, fuel, now):
    """Every station on the map, kept small: lists instead of objects.

    The averages come from here, so the map and the region screen always agree.
    """
    def summary(sellers):
        prices = [s.prices[fuel].price for s in sellers if not s.prices[fuel].suspect]
        return dict(average=round(mean(prices), 4) if prices else None,
                    cheapest=min(prices, default=None), n_stations=len(prices))
    sellers = snap.by_fuel[fuel]
    districts = {}
    for s in sellers:
        if s.district:
            districts.setdefault(s.district, []).append(s)
    rows = []
    for s in snap.located(fuel)[0]:
        p = s.prices[fuel]
        rows.append([s.id, s.name, s.brand, s.municipality, s.district, round(s.lat, 5),
                     round(s.lon, 5), p.price, int(p.suspect), int(open_now(s.hours, now) is False)])
    return dict(fuel=fuel, national=summary(sellers),
                districts=[dict(name=d, **summary(g)) for d, g in sorted(districts.items())],
                fields=["id", "name", "brand", "municipality", "district", "lat", "lon", "price",
                        "suspect", "closed"],
                stations=rows)


# --- screen B -------------------------------------------------------------

def within(snap, lat, lon, fuel, radius_km):
    """[(distance, station)] inside the radius, cheapest first, then nearest."""
    stations, lats, lons = snap.located(fuel)
    if not stations:
        return []
    distances = haversine_km(lat, lon, lats, lons)
    found = [(float(d), s) for d, s in zip(distances, stations) if d <= radius_km]
    return sorted(found, key=lambda x: (x[1].prices[fuel].price, x[0]))


def best_answer(found, fuel, now):
    """Cheapest believable station that is not known to be closed right now."""
    usable = [x for x in found if not x[1].prices[fuel].suspect]
    return next((x for x in usable if open_now(x[1].hours, now) is not False),
                usable[0] if usable else None)


def nearby(snap, lat, lon, fuel, radius_km, now):
    def out(item):
        return item and station_json(item[1], fuel, now, distance_km=round(item[0], 2))
    found = within(snap, lat, lon, fuel, radius_km)
    best = best_answer(found, fuel, now)
    result = dict(fuel=fuel, radius_km=radius_km, best=out(best),
                  stations=[out(x) for x in found], counterpart=None, nearest=None)
    other = COUNTERPART.get(fuel)
    if other:
        # Worth mentioning only when it is cheaper, or when it is all there is.
        alt = best_answer(within(snap, lat, lon, other, radius_km), other, now)
        if alt and (not best or alt[1].prices[other].price < best[1].prices[fuel].price):
            result["counterpart"] = dict(station_json(alt[1], other, now,
                                                      distance_km=round(alt[0], 2)), fuel=other)
    if not found:
        everywhere = within(snap, lat, lon, fuel, 1000)
        result["nearest"] = out(min(everywhere, key=lambda x: x[0], default=None))
    return result
