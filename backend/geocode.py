"""Address -> coordinates, from OpenStreetMap data.

- Suggestions while typing: Photon (photon.komoot.io). Its free server is for light
  use and has no guarantees, so answers are cached and the whole site has a cap.
- Submitted text: Nominatim. At most 1 request a second, cached, and never used
  while typing, which its policy forbids. Still works when Photon does not.
"""
import json
import logging
import sqlite3
import threading
import time
import urllib.parse
import urllib.request

from .cache import RateLimit, TTLCache
from .config import USER_AGENT

log = logging.getLogger("atestar.geocode")

URL = "https://nominatim.openstreetmap.org/search"
PHOTON_URL = "https://photon.komoot.io/api/"
MAINLAND = dict(south=36.9, north=42.2, west=-9.6, east=-6.1)


class GeocodeError(Exception):
    pass


def in_mainland(lat, lon):
    return (MAINLAND["south"] <= lat <= MAINLAND["north"]
            and MAINLAND["west"] <= lon <= MAINLAND["east"])


def short_label(item):
    """'Rua X, Almada' instead of Nominatim's full administrative chain."""
    a = item.get("address", {})
    road = " ".join(filter(None, (a.get("road"), a.get("house_number"))))
    town = next((a[k] for k in ("city", "town", "village", "municipality", "county") if a.get(k)), "")
    parts = []
    for part in (item.get("name"), road, town, a.get("county")):
        if part and not any(part.lower() in p.lower() for p in parts):
            parts.append(part)
    return ", ".join(parts[:3]) or item.get("display_name", "")


# Map objects nobody means when typing an address.
NOT_PLACES = {"platform", "bus_stop", "stop", "census", "historic"}


def suggestion(p):
    """Photon properties -> (title, detail): the street, then where it is."""
    street = " ".join(filter(None, (p.get("street"), p.get("housenumber"))))
    title = p.get("name") or street or p.get("locality") or p.get("city") or ""
    town = " ".join(filter(None, (p.get("postcode"), p.get("city"))))
    parts = [street, p.get("district") or p.get("locality"), town]
    if not p.get("city") or p.get("type") == "city":
        parts = [p.get("county") and f"distrito de {p['county']}"]
    return title, ", ".join(dict.fromkeys(x for x in parts if x and x != title))


class Geocoder:
    def __init__(self, cache_path, fetch=None, photon=None):
        self._fetch = fetch or self._nominatim
        self._photon = photon or self._ask_photon
        self._suggested = TTLCache(24 * 3600, size=5000)
        self._budget = RateLimit(90, 60)  # all visitors together
        self._lock, self._last = threading.Lock(), 0.0
        self._db = sqlite3.connect(cache_path, check_same_thread=False, isolation_level=None)
        self._db.execute("CREATE TABLE IF NOT EXISTS geocode "
                         "(query TEXT PRIMARY KEY, results TEXT NOT NULL)")

    def search(self, text):
        """Up to 5 places in mainland Portugal: [{label, lat, lon}]."""
        key = " ".join(text.lower().split())
        with self._lock:  # one request at a time also enforces the rate limit
            hit = self._db.execute("SELECT results FROM geocode WHERE query = ?", (key,)).fetchone()
            if hit:
                return json.loads(hit[0])
            time.sleep(max(0.0, 1.1 - (time.monotonic() - self._last)))
            try:
                items = self._fetch(key)
            except (OSError, ValueError) as exc:
                raise GeocodeError(str(exc)) from exc
            finally:
                self._last = time.monotonic()
            results, labels = [], set()
            for item in items:
                lat, lon, label = float(item["lat"]), float(item["lon"]), short_label(item)
                if in_mainland(lat, lon) and label not in labels:
                    labels.add(label)
                    results.append(dict(label=label, lat=round(lat, 6), lon=round(lon, 6)))
            self._db.execute("INSERT OR REPLACE INTO geocode VALUES (?, ?)",
                             (key, json.dumps(results, ensure_ascii=False)))
            return results

    def suggest(self, text):
        """Up to 6 addresses for unfinished text: [{title, detail, label, lat, lon}].

        Only a convenience, so any trouble means no suggestions, not an error.
        """
        key = " ".join(text.lower().split())
        found = self._suggested.get(key)
        if found is not None:
            return found
        if not self._budget.allow("all"):
            return []
        try:
            features = self._photon(key)["features"]
        except (OSError, ValueError, KeyError) as exc:
            log.warning("suggestions failed: %s", exc)
            return []
        found, labels = [], set()
        for f in features:
            p, (lon, lat) = f["properties"], f["geometry"]["coordinates"]
            title, detail = suggestion(p)
            place = " ".join(filter(None, (p.get("postcode"), p.get("city"))))
            label = ", ".join(dict.fromkeys(filter(None, (title, place))))
            if p.get("countrycode") != "PT" or p.get("osm_value") in NOT_PLACES or not title \
                    or not in_mainland(lat, lon) or (title, detail) in labels:
                continue
            labels.add((title, detail))
            found.append(dict(title=title, detail=detail, label=label,
                              lat=round(lat, 6), lon=round(lon, 6)))
        self._suggested.set(key, found[:6])
        return found[:6]

    @staticmethod
    def _ask_photon(query):
        m = MAINLAND
        params = urllib.parse.urlencode(dict(
            q=query, limit=12, bbox=f"{m['west']},{m['south']},{m['east']},{m['north']}"))
        request = urllib.request.Request(f"{PHOTON_URL}?{params}",
                                         headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(request, timeout=4) as response:
            return json.load(response)

    @staticmethod
    def _nominatim(query):
        m = MAINLAND
        params = urllib.parse.urlencode(dict(
            q=query, format="jsonv2", addressdetails=1, limit=5, countrycodes="pt",
            viewbox=f"{m['west']},{m['north']},{m['east']},{m['south']}", bounded=1,
            **{"accept-language": "pt-PT"}))
        request = urllib.request.Request(f"{URL}?{params}", headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(request, timeout=10) as response:
            return json.load(response)
