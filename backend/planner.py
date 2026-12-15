"""Screen C: where to refuel along a route, for two or three routing calls."""
import re
from dataclasses import dataclass
from statistics import mean
from typing import Optional

import numpy as np

from .cache import TTLCache
from .data import station_json
from .routing import NoRoute

# Distance to the route is only a cheap pre-filter. Near a motorway the next exit
# may be far away, so the corridor is wide there and the matrix decides.
CORRIDOR_MOTORWAY_KM, CORRIDOR_ROAD_KM = 10.0, 3.0
MAX_DETOUR_MIN = 10  # nobody is sent further out of their way than this
# Up to here one square matrix does it: 56 x 56 = 3,136 pairs, under the 3,500 limit.
# Above, two thin ones (origin to all, all to destination) measure every station.
ONE_CALL_STATIONS = 55

# A motorway station this close to the motorway part of the route is one of its
# service areas, on one carriageway or the other.
SERVICE_AREA_KM = 0.4
# Pulling into a service area on our own side costs the router very little. The
# one across the motorway means driving to an exit and back.
SERVICE_AREA_MAX_DETOUR_S, SERVICE_AREA_MAX_DETOUR_KM = 120, 1.5

HEADINGS = {"norte-sul": (-1, 0), "sul-norte": (1, 0), "este-oeste": (0, -1),
            "oeste-este": (0, 1), "nascente-poente": (0, -1), "poente-nascente": (0, 1)}


@dataclass
class Candidate:
    station: object
    offset_km: float       # straight line to the route
    along_km: float        # position along the route
    service_area: bool     # beside the motorway we are driving on
    same_side: Optional[bool]  # from DGEG's "Sentido"; None if unknown or unclear
    on_toll: bool
    detour_s: float = 0.0
    detour_km: float = 0.0
    on_route: bool = False


def project(points, origin):
    """Flat x, y in km around `origin`; accurate enough for distances of ~10 km."""
    scale = 111.195
    return np.column_stack([(points[:, 1] - origin[1]) * scale * np.cos(np.radians(points[:, 0])),
                            (points[:, 0] - origin[0]) * scale])


def same_side(direction, heading):
    """Is a service area with this 'Sentido' on our carriageway?"""
    wanted = HEADINGS.get(re.sub(r"\s*[-–/]\s*", "-", (direction or "").strip().lower()))
    length = np.hypot(*heading)
    if not wanted or not length:
        return None
    cosine = float(np.dot(wanted, heading) / length)
    return None if abs(cosine) < 0.35 else cosine > 0


def corridor(route, stations, range_km=None):
    """Stations worth considering, with their position along the route."""
    if not stations or len(route.points) < 2:
        return []
    origin = route.points.mean(axis=0)
    xy = project(route.points, origin)
    start, step = xy[:-1], np.diff(xy, axis=0)
    length = np.hypot(step[:, 0], step[:, 1])
    total = length.sum() or 1.0
    # Stretch so that positions agree with the provider's own distance.
    along = np.concatenate([[0], np.cumsum(length)]) * (route.distance_m / 1000 / total)
    spots = project(np.array([(s.lat, s.lon) for s in stations]), origin)

    found = []
    for station, spot in zip(stations, spots):
        t = np.clip(((spot - start) * step).sum(axis=1) / np.maximum(length ** 2, 1e-12), 0, 1)
        gap = spot - (start + step * t[:, None])
        distance = np.hypot(gap[:, 0], gap[:, 1])
        limit = np.where(route.motorway, CORRIDOR_MOTORWAY_KM, CORRIDOR_ROAD_KM)
        if not (distance <= limit).any():
            continue
        i = int(distance.argmin())
        position = float(along[i] + t[i] * (along[i + 1] - along[i]))
        if range_km is not None and position > range_km:
            continue
        on_motorway = np.where(route.motorway, distance, np.inf)
        service_area = station.on_motorway and bool(on_motorway.min() <= SERVICE_AREA_KM)
        # Heading over ~10 km, so a local bend does not mislead.
        a, b = np.searchsorted(along, [position - 5, position + 5])
        b = min(b, len(xy) - 1)
        east, north = xy[b] - xy[min(a, b)]
        found.append(Candidate(station, float(distance[i]), position, service_area,
                               same_side(station.direction, np.array([north, east]))
                               if service_area else None, bool(route.toll[i])))
    return found


def net_saving(reference, price, litres, detour_km, consumption):
    """Euros saved; consumption in L/100 km."""
    return (reference - price) * litres - detour_km * consumption / 100 * price


def score(saving, detour_min, time_value):
    """Saving minus what the extra driving time is worth; time_value in EUR/hour."""
    return saving - detour_min / 60 * time_value


class Planner:
    def __init__(self, provider, ttl=3 * 3600):
        self.provider = provider
        self._routes, self._matrices = TTLCache(ttl, 500), TTLCache(ttl, 500)

    def _route(self, origin, destination, key):
        route = self._routes.get(key)
        if route is None:
            route = self.provider.route(origin, destination)
            self._routes.set(key, route)
        return route

    def _legs(self, origin, destination, stations, key):
        """Origin to each station, each station to the destination, and the direct trip.

        Returns (seconds, metres), each as (there, onward, direct)."""
        key = (key, tuple(s.id for s in stations))
        legs = self._matrices.get(key)
        if legs is None:
            spots = [(s.lat, s.lon) for s in stations]
            if len(spots) <= ONE_CALL_STATIONS:
                tables = self.provider.matrix([origin, *spots], [*spots, destination])
                legs = [(t[0, :-1], t[1:, -1], t[0, -1]) for t in tables]
            else:
                there = self.provider.matrix([origin], [*spots, destination])
                onward = self.provider.matrix(spots, [destination])
                legs = [(a[0, :-1], b[:, 0], a[0, -1]) for a, b in zip(there, onward)]
            self._matrices.set(key, legs)
        return legs

    def measure(self, candidates, origin, destination, key, range_km=None):
        """Fill in detours; drop what cannot be reached."""
        seconds, metres = self._legs(origin, destination, [c.station for c in candidates], key)
        kept = []
        for i, c in enumerate(candidates):
            c.detour_s, c.detour_km = (there[i] + onward[i] - direct
                                       for there, onward, direct in (seconds, metres))
            c.detour_km /= 1000
            if not (np.isfinite(c.detour_s) and np.isfinite(c.detour_km)):
                continue
            if range_km is not None and metres[0][i] / 1000 > range_km:
                continue
            c.detour_s, c.detour_km = max(0.0, float(c.detour_s)), max(0.0, float(c.detour_km))
            c.on_route = c.service_area and (
                c.same_side is True or (c.detour_s <= SERVICE_AREA_MAX_DETOUR_S
                                        and c.detour_km <= SERVICE_AREA_MAX_DETOUR_KM))
            if c.on_route:
                # On our own carriageway: stopping needs no detour.
                c.detour_s = c.detour_km = 0.0
            kept.append(c)
        return kept

    def plan(self, snap, origin, destination, fuel, now, litres=40.0, fill_min=5.0,
             consumption=6.0, range_km=None, max_detour_min=MAX_DETOUR_MIN, time_value=10.0):
        max_detour_min = min(max_detour_min, MAX_DETOUR_MIN)
        key = tuple(round(x, 3) for x in (*origin, *destination))
        route = self._route(origin, destination, key)
        if len(route.points) < 2:
            raise NoRoute("empty route")
        distance_km, fastest_min = route.distance_m / 1000, round(route.duration_s / 60)
        result = dict(
            fuel=fuel, distance_km=round(distance_km, 1), fastest_min=fastest_min,
            geometry=thin(route.points), attribution=self.provider.attribution,
            assumptions=dict(litres=litres, fill_min=fill_min, consumption=consumption,
                             range_km=range_km, max_detour_min=max_detour_min,
                             time_value=time_value),
            must_stop=range_km is not None and range_km < distance_km,
            reference=None, best=None, stations=[], on_route_option=None, n_candidates=0,
            n_beyond_detour=0)

        stations = [s for s in snap.located(fuel)[0] if not s.prices[fuel].suspect]
        candidates = corridor(route, stations, range_km)
        result["n_candidates"] = len(candidates)
        # A service area on the other carriageway is never an option.
        usable = [c for c in candidates if not (c.service_area and c.same_side is False)]
        if not usable:
            return result
        options = self.measure(usable, origin, destination, key, range_km)
        if not options:
            return result

        def price(c):
            return c.station.prices[fuel].price
        areas = [c for c in options if c.on_route]
        if areas:
            cheapest = min(areas, key=price)
            reference = price(cheapest)
            result["reference"] = dict(kind="service_area", price=reference,
                                       station=cheapest.station.name)
        else:
            reference = mean(price(c) for c in candidates)
            result["reference"] = dict(kind="average", price=round(reference, 4),
                                       n_stations=len(candidates))

        def out(c):
            detour_min = round(c.detour_s / 60)
            # Rounded first, so the parts always add up on screen.
            total = detour_min + fill_min
            return station_json(
                c.station, fuel, now, along_km=round(c.along_km, 1), on_route=c.on_route,
                detour_min=detour_min, detour_km=round(c.detour_km, 1), fill_min=fill_min,
                total_min=total, trip_min=fastest_min + total,
                may_add_toll=not c.on_route and c.on_toll,
                net_saving=round(net_saving(reference, price(c), litres, c.detour_km,
                                            consumption), 2))
        everything = [out(c) for c in options]
        near = [s for s in everything if s["detour_min"] <= max_detour_min]
        result["n_beyond_detour"] = len(everything) - len(near)
        if not near:
            return result
        ranked = sorted(near, key=lambda s: (-score(s["net_saving"], s["detour_min"], time_value),
                                             s["detour_min"]))
        result["stations"] = ranked  # all of them, best first
        result["best"] = next((s for s in ranked if s["open_now"] is not False), ranked[0])
        result["on_route_option"] = next((s for s in ranked if s["on_route"]), None)
        return result


def thin(points, limit=1500):
    """Enough points to draw the route without sending tens of thousands."""
    step = max(1, len(points) // limit)
    chosen = list(points[::step])
    if step > 1:
        chosen.append(points[-1])
    return [[round(float(a), 5), round(float(b), 5)] for a, b in chosen]
