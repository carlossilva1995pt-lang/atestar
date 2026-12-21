"""The portal's API and static site.

    uvicorn backend.app:app --no-access-log

Access logs stay off on purpose: query strings contain visitors' locations.
"""
import logging
import re
from contextlib import closing
from datetime import datetime, timezone
from typing import Literal, Optional
from urllib.parse import quote

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.staticfiles import StaticFiles

from . import config
from .addresses import Addresses
from . import breakdown as costs
from .outlook import outlook as news_outlook
from .cache import RateLimit
from .data import (COUNTERPART, DATA_DELAYED_AFTER, LISBON, MAIN_FUELS, Data, RemoteData, nearby,
                   parse_utc, price_map, region_summary, regions, station_json)
from .geocode import GeocodeError, Geocoder, in_mainland
from .history import (DAILY_PERIODS, MAX_BRANDS, local_history, remote_history,
                      station_trend, trends)
from .planner import MAX_DETOUR_MIN, Planner
from .routing import NoRoute, OpenRouteService, RoutingBusy, RoutingError

log = logging.getLogger("atestar")

CSP = ("default-src 'self'; img-src 'self' data: https://basemaps.cartocdn.com https://tile.openstreetmap.org; "
       "style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'")


OSM = '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'


def map_tiles(key):
    """Where the maps' background comes from, and the credit it requires."""
    if key:
        return dict(url="https://basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png?key="
                    + quote(key, safe=""), attribution=OSM + ', © <a href="https://carto.com/attributions">CARTO</a>',
                    max_zoom=20)
    return dict(url="https://tile.openstreetmap.org/{z}/{x}/{y}.png", attribution=OSM, max_zoom=19)


def error(status, code, message):
    """`code` is for the interface, `message` is ready to show."""
    return HTTPException(status, dict(code=code, message=message))


def create_app(data, geocoder, provider=None, now=lambda: datetime.now(timezone.utc), history=None,
               addresses=None, taxes=None, tiles_key=""):
    taxes = taxes or costs.load()
    app = FastAPI(title="Atestar", docs_url="/api/docs", openapi_url="/api/openapi.json",
                  redoc_url=None)
    app.add_middleware(GZipMiddleware, minimum_size=1000)
    planner = Planner(provider) if provider else None
    limits = dict(suggest=RateLimit(120, 60), geocode=RateLimit(20, 60), route=RateLimit(20, 60))

    @app.middleware("http")
    async def headers(request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        if not request.url.path.startswith("/api/docs"):
            response.headers["Content-Security-Policy"] = CSP
        # Browsers must revalidate (cheap, via ETag), so a deploy shows at once.
        response.headers.setdefault("Cache-Control", "no-cache")
        return response

    def limit(name, request):
        who = config.VISITOR_HEADER and request.headers.get(config.VISITOR_HEADER) or \
            (request.client.host if request.client else "?")
        if not limits[name].allow(who):
            raise error(429, "slow_down", "Demasiados pedidos seguidos. Tente daqui a um minuto.")

    def current(fuel=None):
        snap = data.snapshot()
        if snap is None:
            raise error(503, "no_data", "Ainda não há dados de preços. Tente mais tarde.")
        if fuel is not None and fuel not in snap.fuels:
            raise error(404, "unknown_fuel", "Combustível desconhecido.")
        return snap

    def place(text):
        """'38.7,-9.1' or an address -> dict(label, lat, lon)."""
        match = re.fullmatch(r"\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*", text)
        if match:
            lat, lon = map(float, match.groups())
            if not in_mainland(lat, lon):
                raise error(422, "outside", "O Atestar só cobre Portugal continental.")
            return dict(label=None, lat=lat, lon=lon)
        found = search(text)
        if not found:
            raise error(404, "place_not_found", f"Não encontrámos «{text}» em Portugal continental.")
        return found[0]

    def search(text):
        try:
            return geocoder.search(text)
        except GeocodeError as exc:
            log.warning("geocoding failed: %s", exc)
            raise error(503, "geocode_failed", "A pesquisa de moradas não está a responder. "
                                               "Tente daqui a pouco.")

    @app.get("/api/meta")
    def meta():
        snap = current()
        seen = parse_utc(snap.run["seen_at"])
        return dict(source="DGEG", last_update=snap.run["seen_at"], status=snap.run["status"],
                    delayed=now() - seen > DATA_DELAYED_AFTER, n_stations=len(snap.stations),
                    n_prices=sum(len(s.prices) for s in snap.stations.values()),
                    routing=planner is not None)

    @app.get("/api/live")
    async def live():
        """For the host: the server answers. `async`, so slow requests cannot hold it up."""
        return dict(ok=True)

    @app.get("/api/health")
    def health():
        """For an uptime monitor: fails when the hourly collector has stopped."""
        if meta()["delayed"]:
            raise error(503, "delayed", "A recolha de preços está atrasada.")
        return dict(ok=True)

    @app.get("/api/fuels")
    def fuels():
        snap = current()
        order = {f: i for i, f in enumerate(MAIN_FUELS)}
        return [dict(**f, main=f["id"] in order, counterpart=COUNTERPART.get(f["id"]),
                     n_stations=len(snap.by_fuel[f["id"]]))
                for f in sorted(snap.fuels.values(),
                                key=lambda f: (order.get(f["id"], 99), f["name"]))]

    @app.get("/api/regions")
    def region_list():
        return regions(current())

    @app.get("/api/region-summary")
    def summary(level: Literal["municipality", "district", "national"], region: str, fuel: int):
        snap = current(fuel)
        if not any(r["level"] == level and r["region"] == region for r in regions(snap)):
            raise error(404, "unknown_region", "Região desconhecida.")
        return dict(**region_summary(snap, level, region, fuel, now()),
                    last_update=snap.run["seen_at"])

    @app.get("/api/price-breakdown")
    def price_breakdown(fuel: int):
        snap = current(fuel)
        if fuel not in costs.KIND:
            raise error(404, "no_breakdown", "Só explicamos o preço da gasolina e do gasóleo.")
        found = costs.breakdown(region_summary(snap, "national", "Portugal", fuel, now()), fuel,
                                now().astimezone(LISBON).date(),
                                costs.merge(taxes, snap.isp_rates, snap.eurusd))
        if found is None:
            raise error(503, "no_taxes", "Ainda não temos as taxas em vigor. Tente mais tarde.")
        return dict(**found, last_update=snap.run["seen_at"])

    @app.get("/api/outlook")
    def price_outlook():
        snap = current(None)
        return dict(**news_outlook(snap.trends, now()), last_update=snap.run["seen_at"])

    @app.get("/api/map")
    def station_map(fuel: int):
        snap = current(fuel)
        return dict(**price_map(snap, fuel, now()), last_update=snap.run["seen_at"])

    @app.get("/api/tiles")
    def map_source():
        """The tile address for the maps. Not cached, so a replaced key takes effect at once."""
        return map_tiles(tiles_key)

    @app.get("/api/station/{station_id}")
    def station(station_id: int, fuel: int):
        snap = current(fuel)
        found = snap.stations.get(station_id)
        if found is None or fuel not in found.prices:
            raise error(404, "unknown_station", "Este posto já não vende este combustível.")
        return station_json(found, fuel, now())

    def open_history():
        conn = history and history.open()
        if not conn:
            raise error(503, "no_history", "O histórico de preços ainda não está disponível.")
        return conn

    @app.get("/api/station/{station_id}/trend")
    def one_station_trend(station_id: int, fuel: int, days: Literal["30", "90"] = "30"):
        """A station's daily price next to the average of its municipality."""
        found = current(fuel).stations.get(station_id)
        if found is None or fuel not in found.prices:
            raise error(404, "unknown_station", "Este posto já não vende este combustível.")
        with closing(open_history()) as conn:
            result = station_trend(conn, station_id, found.municipality, fuel, int(days), now())
        if result is None:
            raise error(503, "no_history", "O histórico de preços ainda não está disponível.")
        return result

    @app.get("/api/trends")
    def trend(fuel: int, level: Literal["municipality", "district", "national"] = "national",
              region: str = "Portugal", brands: str = Query("", max_length=300),
              period: Literal["4w", "3m", "1y", "all"] = "3m",
              granularity: Literal["week", "day"] = "week",
              source: Literal["own", "dgeg"] = "own"):
        """Averages by week or day. `brands` is a list separated by |. Changes are in cents.

        `source=dgeg` is DGEG's own national average: before discounts, weighted by
        litres sold, since 2015. It is never mixed with ours.
        """
        snap = current(fuel)
        if not any(r["level"] == level and r["region"] == region for r in regions(snap)):
            raise error(404, "unknown_region", "Região desconhecida.")
        chosen = list(dict.fromkeys(b for b in brands.split("|") if b))
        if len(chosen) > MAX_BRANDS:
            raise error(422, "too_many_brands", f"Escolha até {MAX_BRANDS} marcas.")
        if source == "dgeg" and (level != "national" or chosen):
            raise error(422, "national_only", "A DGEG só publica a média nacional, sem marcas.")
        if granularity == "day" and period not in DAILY_PERIODS:
            raise error(422, "daily_too_long", "A vista diária só existe até 3 meses.")
        with closing(open_history()) as conn:
            return dict(**trends(conn, level, region, chosen, fuel, period, granularity, source, now()),
                        last_update=snap.run["seen_at"])

    @app.get("/api/nearby")
    def near(fuel: int, lat: float = Query(ge=-90, le=90), lon: float = Query(ge=-180, le=180),
             radius_km: float = Query(5, gt=0, le=50)):
        snap = current(fuel)
        if not in_mainland(lat, lon):
            raise error(422, "outside", "O Atestar só cobre Portugal continental.")
        return dict(**nearby(snap, lat, lon, fuel, radius_km, now()),
                    last_update=snap.run["seen_at"])

    @app.get("/api/suggest")
    def suggest(request: Request, q: str = Query(min_length=3, max_length=200)):
        """Addresses for text still being typed."""
        limit("suggest", request)
        return addresses.suggest(q) if addresses else []

    @app.get("/api/geocode")
    def geocode(request: Request, q: str = Query(min_length=2, max_length=200)):
        limit("geocode", request)
        return search(q)

    @app.get("/api/route")
    def route(request: Request, fuel: int,
              origin: str = Query(alias="from", min_length=2, max_length=200),
              destination: str = Query(alias="to", min_length=2, max_length=200),
              litres: float = Query(40, gt=0, le=200), fill_min: float = Query(5, ge=0, le=60),
              consumption: float = Query(6, gt=0, le=50),
              range_km: Optional[float] = Query(None, gt=0, le=2000),
              max_detour_min: float = Query(MAX_DETOUR_MIN, ge=0, le=MAX_DETOUR_MIN),
              time_value: float = Query(10, ge=0, le=200)):
        snap = current(fuel)
        if planner is None:
            raise error(503, "routing_off", "O planeamento de trajetos ainda não está disponível.")
        limit("route", request)
        start, end = place(origin), place(destination)
        a, b = (start["lat"], start["lon"]), (end["lat"], end["lon"])
        try:
            plan = planner.plan(snap, a, b, fuel, now(), litres, fill_min, consumption, range_km,
                                max_detour_min, time_value)
        except RoutingBusy:
            raise error(503, "routing_busy", "O serviço de trajetos está muito ocupado. "
                                             "Tente daqui a pouco.")
        except NoRoute:
            raise error(422, "no_route", "Não encontrámos um caminho de carro entre estes dois pontos.")
        except RoutingError:
            raise error(503, "routing_failed", "O serviço de trajetos não está a responder. "
                                               "Tente daqui a pouco.")
        return dict(origin=start, destination=end, **plan, last_update=snap.run["seen_at"])

    app.mount("/", StaticFiles(directory=config.ROOT / "frontend", html=True), name="site")
    return app


def default_app():
    provider = OpenRouteService(config.ORS_API_KEY, config.ORS_BASE_URL) if config.ORS_API_KEY else None
    data = RemoteData(config.DATA_URL) if config.DATA_URL else Data(config.DB_PATH)
    history = remote_history(config.HISTORY_URL) if config.HISTORY_URL else local_history(config.DB_PATH)
    return create_app(data, Geocoder(config.CACHE_DB_PATH), provider, history=history,
                      addresses=Addresses(), tiles_key=config.CARTO_KEY)


def __getattr__(name):
    # Built on first use, so importing this module in tests touches no files.
    if name == "app":
        globals()["app"] = default_app()
        return globals()["app"]
    raise AttributeError(name)
