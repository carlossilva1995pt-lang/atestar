"""Address -> coordinates, with Nominatim (OpenStreetMap).

Usage policy: at most 1 request a second, an identifiable User-Agent, caching and
no autocomplete. Searches therefore only run when the visitor submits the form.
"""
import json
import sqlite3
import threading
import time
import urllib.parse
import urllib.request

from .config import USER_AGENT

URL = "https://nominatim.openstreetmap.org/search"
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


class Geocoder:
    def __init__(self, cache_path, fetch=None):
        self._fetch = fetch or self._nominatim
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
