"""Settings from the environment, with .env as a fallback."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load_env(path=ROOT / ".env"):
    if not path.exists():
        return
    for line in path.read_text("utf-8").splitlines():
        key, sep, value = line.strip().partition("=")
        if sep and not key.startswith("#"):
            os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


load_env()
ON_VERCEL = bool(os.environ.get("VERCEL"))
ON_RENDER = bool(os.environ.get("RENDER"))
HOSTED = ON_VERCEL or ON_RENDER
# The header in which the host writes the visitor's address. Others can be faked.
VISITOR_HEADER = "x-real-ip" if ON_VERCEL else "cf-connecting-ip" if ON_RENDER else None
# Where the hourly job publishes prices. Used when hosted; set it to try that locally.
DATA_URL = os.environ.get("ATESTAR_DATA_URL") or (
    "https://raw.githubusercontent.com/carlossilva1995pt-lang/atestar/data/current.db.gz"
    if HOSTED else "")
# The trends screen's data, published next to it.
HISTORY_URL = os.environ.get("ATESTAR_HISTORY_URL") or (
    DATA_URL.replace("current.db.gz", "history.db.gz") if "current.db.gz" in DATA_URL else "")
DB_PATH = os.environ.get("ATESTAR_DB") or str(ROOT / "atestar.db")
# Hosted, files are lost when the server restarts, and Vercel can only write to /tmp.
CACHE_DB_PATH = os.environ.get("ATESTAR_CACHE_DB") or (
    "/tmp/cache.db" if HOSTED else str(ROOT / "cache.db"))
ORS_API_KEY = os.environ.get("ORS_API_KEY") or ""
ORS_BASE_URL = os.environ.get("ORS_BASE_URL") or "https://api.heigit.org/openrouteservice"
USER_AGENT = os.environ.get("ATESTAR_USER_AGENT") or \
    "Atestar/0.1 (public fuel-price tool; +https://github.com/carlossilva1995pt-lang/atestar)"
# Map tiles. CARTO's key is public by design: it goes in every tile address the browser asks
# for, and CARTO's terms forbid serving their tiles through our own server. Without it, the
# maps use OpenStreetMap's own tiles, which are fine for testing but not for real traffic.
CARTO_KEY = os.environ.get("CARTO_BASEMAPS_KEY") or ""
