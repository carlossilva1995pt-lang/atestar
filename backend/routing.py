"""Routing providers. The rest of the code only knows `RoutingProvider`, so
openrouteservice can be replaced by a self-hosted OSRM later."""
import json
import logging
import urllib.error
import urllib.request
from dataclasses import dataclass

import numpy as np

log = logging.getLogger("atestar.routing")


class RoutingError(Exception):
    """The provider failed for a reason the visitor cannot fix."""


class RoutingBusy(RoutingError):
    """Quota used up or too many requests."""


class NoRoute(RoutingError):
    """No road connection between the two points."""


@dataclass
class Route:
    points: np.ndarray       # (n, 2) lat, lon
    duration_s: float
    distance_m: float
    motorway: np.ndarray     # (n - 1,) bool, one per segment
    toll: np.ndarray         # (n - 1,) bool


class RoutingProvider:
    name = attribution = ""

    def route(self, origin, destination):
        """Route between two (lat, lon) points."""
        raise NotImplementedError

    def matrix(self, sources, destinations):
        """(seconds, metres), one row per source. NaN where unreachable."""
        raise NotImplementedError


class OpenRouteService(RoutingProvider):
    name = "openrouteservice"
    attribution = "© openrouteservice.org by HeiGIT | Map data © OpenStreetMap contributors"
    MAX_PAIRS = 3500

    def __init__(self, key, base_url, post=None):
        self.key, self.base_url = key, base_url.rstrip("/")
        self._post = post or self._http_post

    def route(self, origin, destination):
        body = self._post("/v2/directions/driving-car/geojson", {
            "coordinates": [[origin[1], origin[0]], [destination[1], destination[0]]],
            "extra_info": ["waycategory", "tollways"], "instructions": False})
        try:
            feature = body["features"][0]
            points = np.array([(p[1], p[0]) for p in feature["geometry"]["coordinates"]], float)
            properties = feature["properties"]
            summary, extras = properties["summary"], properties.get("extras") or {}
        except (KeyError, IndexError, TypeError) as exc:
            raise RoutingError(f"unexpected directions response: {str(body)[:200]}") from exc
        n = max(len(points) - 1, 0)
        category = self._per_segment(extras, "waycategory", n)
        # waycategory is a bit mask: 1 = motorway, 2 = toll.
        toll = (category & 2 > 0) | (self._per_segment(extras, "tollways", n) > 0)
        # A zero-length route comes back with an empty summary.
        return Route(points, summary.get("duration", 0.0), summary.get("distance", 0.0),
                     category & 1 > 0, toll)

    @staticmethod
    def _per_segment(extras, key, n):
        out = np.zeros(n, int)
        for start, end, value in (extras.get(key) or {}).get("values", []):
            out[start:end] = int(value)
        return out

    def matrix(self, sources, destinations):
        if len(sources) * len(destinations) > self.MAX_PAIRS:
            raise ValueError("matrix too large")
        places = list(dict.fromkeys([*sources, *destinations]))
        index = {p: i for i, p in enumerate(places)}
        body = self._post("/v2/matrix/driving-car", {
            "locations": [[lon, lat] for lat, lon in places],
            "sources": [index[p] for p in sources],
            "destinations": [index[p] for p in destinations],
            "metrics": ["duration", "distance"], "units": "m"})
        try:
            return (np.array(body["durations"], float), np.array(body["distances"], float))
        except (KeyError, TypeError, ValueError) as exc:
            raise RoutingError(f"unexpected matrix response: {str(body)[:200]}") from exc

    def _http_post(self, path, payload):
        request = urllib.request.Request(
            self.base_url + path, json.dumps(payload).encode(),
            {"Authorization": self.key, "Content-Type": "application/json",
             "Accept": "application/json, application/geo+json"})
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                return json.load(response)
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:300]
            log.warning("openrouteservice %s: HTTP %s %s", path, exc.code, detail)
            if exc.code in (403, 429):  # 403 is also what a bad key returns: see the log
                raise RoutingBusy(detail) from exc
            if '"code":2009' in detail.replace(" ", "") or '"code":2010' in detail.replace(" ", ""):
                raise NoRoute(detail) from exc
            raise RoutingError(f"HTTP {exc.code}") from exc
        except (OSError, ValueError) as exc:
            log.warning("openrouteservice %s: %s", path, exc)
            raise RoutingError(str(exc)) from exc
