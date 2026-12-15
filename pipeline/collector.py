"""Hourly job: copy every mainland fuel price from DGEG and log what changed.

    python collector.py                              live run
    python collector.py --from-file DIR --seen-at T  ingest a saved snapshot
"""
import argparse
import gzip
import json
import re
import sys
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path

from common import (DEFAULT_DB, DgegClient, DgegError, clean, connect, from_iso,
                    parse_dgeg_time, parse_price, to_iso, utc_now)

PAGE_SIZE = 10_000
MAX_PAGES = 20
MIN_INTERVAL = timedelta(minutes=50)  # never refresh DGEG more than hourly

# The only place that knows DGEG's field names (verified 2026-12-15). The API is
# undocumented, so each of our names maps to a list of candidates, tried in order.
FIELDS = {
    "station_id": ["Id", "IdPosto"],
    "name": ["Nome", "NomePosto"],
    "brand": ["Marca"],
    "station_type": ["TipoPosto"],
    "address": ["Morada"],
    "locality": ["Localidade"],
    "postal_code": ["CodPostal"],
    "municipality": ["Municipio"],
    "district": ["Distrito"],
    "latitude": ["Latitude"],
    "longitude": ["Longitude"],
    "price": ["Preco"],
    "updated_at": ["DataAtualizacao"],
    "total": ["Quantidade"],
}
TEXT_FIELDS = ["name", "brand", "station_type", "address", "locality",
               "postal_code", "municipality", "district"]
STATION_FIELDS = TEXT_FIELDS + ["latitude", "longitude"]

# A complete fetch that lost this many stations at once is more likely a DGEG
# problem than mass closures, so nothing is marked as discontinued.
MASS_LOSS_MIN, MASS_LOSS_SHARE = 20, 0.20


@dataclass
class FuelFetch:
    fuel: int
    name: str
    unit: str = None
    rows: list = field(default_factory=list)
    complete: bool = False
    error: str = None


# --- reading DGEG rows ----------------------------------------------------

def pick(row, key):
    for name in FIELDS[key]:
        if row.get(name) is not None:
            return row[name]
    return None


def station_id_of(row):
    try:
        return int(pick(row, "station_id"))
    except (TypeError, ValueError):
        return None


def coordinates(row):
    """(lat, lon), or (None, None) unless the point is in mainland Portugal."""
    try:
        lat, lon = float(pick(row, "latitude")), float(pick(row, "longitude"))
    except (TypeError, ValueError):
        return None, None
    if 36.9 <= lat <= 42.2 and -9.6 <= lon <= -6.1:
        return lat, lon
    return None, None


def normalise(row):
    """DGEG row -> our names, or None without a station id or usable price."""
    station_id, price = station_id_of(row), parse_price(pick(row, "price"))
    if station_id is None or price is None:
        return None
    out = {key: clean(pick(row, key)) for key in TEXT_FIELDS}
    out["latitude"], out["longitude"] = coordinates(row)
    out.update(station_id=station_id, price=price,
               updated_at=parse_dgeg_time(pick(row, "updated_at")))
    return out


def is_complete(rows):
    """True when we hold every station DGEG says it has for this fuel."""
    if not rows:
        return False
    total = pick(rows[0], "total")
    return total is None or len({station_id_of(r) for r in rows}) >= int(total)


# --- fetching -------------------------------------------------------------

def fetch_fuel(client, fetch, page_size=PAGE_SIZE):
    """Fill in fetch.rows. A failure is recorded, not raised."""
    try:
        for page in range(1, MAX_PAGES + 1):
            rows = client.get("PesquisarPostos", idsTiposComb=fetch.fuel, idMarca="",
                              idTipoPosto="", idDistrito="", idsMunicipios="",
                              qtdPorPagina=page_size, pagina=page) or []
            fetch.rows += rows
            if len(rows) < page_size:
                break
        else:
            fetch.error = "too many pages"
            return fetch
        fetch.complete = is_complete(fetch.rows)
        if not fetch.complete:
            fetch.error = f"incomplete: {len(fetch.rows)} rows"
    except DgegError as exc:
        fetch.error = str(exc)
    return fetch


def fetch_live(client):
    types = client.get("GetTiposCombustiveis")
    if not types:
        raise DgegError("no fuel types returned")
    return [fetch_fuel(client, FuelFetch(int(t["Id"]), clean(t["Descritivo"]),
                                         clean(t.get("UnidadeMedida"))))
            for t in types]


# --- snapshots ------------------------------------------------------------

def _read_json(path):
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as handle:
        return json.load(handle)


def load_snapshot(path):
    """Read one full_<fuel id>.json[.gz] file, or a folder of them."""
    path = Path(path)
    files = sorted(path.glob("full_*.json*")) if path.is_dir() else [path]
    fetches = []
    for file in files:
        match = re.fullmatch(r"full_(\d+)\.json(\.gz)?", file.name)
        if not match:
            raise ValueError(f"{file}: expected a name like full_2101.json")
        rows = _read_json(file).get("resultado") or []
        if not rows:
            continue
        name = clean(rows[0].get("Combustivel")) or match.group(1)
        fetches.append(FuelFetch(int(match.group(1)), name, None, rows,
                                 is_complete(rows)))
    if not fetches:
        raise ValueError(f"no snapshot rows found in {path}")
    return fetches


def save_snapshot(fetches, folder):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    for f in fetches:
        with gzip.open(folder / f"full_{f.fuel}.json.gz", "wt", encoding="utf-8") as out:
            json.dump({"status": True, "resultado": f.rows}, out, ensure_ascii=False)


# --- storing --------------------------------------------------------------

def upsert_stations(conn, stations, seen_at):
    known = {r["station_id"]: r["brand"] for r in
             conn.execute("SELECT station_id, brand FROM stations")}
    for sid, st in stations.items():
        values = [st[f] for f in STATION_FIELDS]
        if sid not in known:
            conn.execute(
                f"INSERT INTO stations (station_id, {', '.join(STATION_FIELDS)}, "
                f"first_seen, last_seen) VALUES (?{', ?' * len(STATION_FIELDS)}, ?, ?)",
                [sid, *values, seen_at, seen_at])
        else:
            sets = ", ".join(f"{f} = COALESCE(?, {f})" for f in STATION_FIELDS)
            conn.execute(f"UPDATE stations SET {sets}, last_seen = ? WHERE station_id = ?",
                         [*values, seen_at, sid])
        if st["brand"] and st["brand"] != known.get(sid):
            conn.execute("INSERT INTO station_brands VALUES (?, ?, ?)",
                         (sid, st["brand"], seen_at))


def choose_valid_from(updated_at, previous, seen_at):
    """DGEG's update time, unless missing, in the future or not after `previous`."""
    if not updated_at or updated_at > seen_at or (previous and updated_at <= previous):
        return seen_at
    return updated_at


def store(conn, fetches, seen_at, source="live", started_at=None):
    """Ingest one snapshot in a single transaction. Returns the run summary."""
    run = dict(started_at=started_at or seen_at, seen_at=seen_at, source=source,
               rows_fetched=sum(len(f.rows) for f in fetches), rows_dropped=0,
               stations_seen=0, first_prices=0, changes_logged=0, discontinued=0)
    notes = [f"{f.name}: {f.error or 'incomplete'}" for f in fetches if not f.complete]

    conn.execute("BEGIN IMMEDIATE")
    try:
        last = conn.execute("SELECT MAX(seen_at) FROM collector_runs "
                            "WHERE status != 'error'").fetchone()[0]
        if last and seen_at <= last:
            raise ValueError(f"snapshot time {seen_at} is not after the last run ({last})")

        stations, observed = {}, {}
        for f in fetches:
            observed[f.fuel] = {}
            for raw in f.rows:
                row = normalise(raw)
                if row is None:
                    run["rows_dropped"] += 1
                    continue
                observed[f.fuel][row["station_id"]] = row
                merged = stations.setdefault(row["station_id"], dict(row))
                for key in STATION_FIELDS:
                    merged[key] = merged[key] if merged[key] is not None else row[key]
        if not stations:
            raise ValueError("no usable rows: " + "; ".join(notes))
        run["stations_seen"] = len(stations)

        conn.executemany(
            "INSERT INTO fuels VALUES (?, ?, ?) ON CONFLICT (fuel) DO UPDATE SET "
            "name = excluded.name, unit = COALESCE(excluded.unit, unit)",
            [(f.fuel, f.name, f.unit) for f in fetches])
        upsert_stations(conn, stations, seen_at)

        state = {(r["station_id"], r["fuel"]): r for r in
                 conn.execute("SELECT * FROM price_state")}
        changes, states = [], []
        for fuel, rows in observed.items():
            for sid, row in rows.items():
                old = state.get((sid, fuel))
                if old is None or old["price"] != row["price"]:
                    valid_from = choose_valid_from(
                        row["updated_at"], old and old["valid_from"], seen_at)
                    changes.append((sid, fuel, row["price"], valid_from, seen_at))
                    run["first_prices" if old is None else "changes_logged"] += 1
                else:
                    valid_from = old["valid_from"]
                states.append((sid, fuel, row["price"], valid_from,
                               row["updated_at"], seen_at))

        for f in fetches:
            if not f.complete:
                continue
            # Raw ids: a listed station with an unreadable price still sells the fuel.
            listed = {station_id_of(r) for r in f.rows}
            active = [k for k, s in state.items() if k[1] == f.fuel and s["price"] is not None]
            gone = [k for k in active if k[0] not in listed]
            if len(gone) >= MASS_LOSS_MIN and len(gone) > MASS_LOSS_SHARE * len(active):
                notes.append(f"{f.name}: {len(gone)} of {len(active)} stations vanished "
                             "at once; not marked as discontinued")
                continue
            for sid, fuel in gone:
                changes.append((sid, fuel, None, seen_at, seen_at))
                states.append((sid, fuel, None, seen_at,
                               state[sid, fuel]["dgeg_updated_at"], seen_at))
            run["discontinued"] += len(gone)

        conn.executemany("INSERT INTO price_changes VALUES (?, ?, ?, ?, ?)", changes)
        conn.executemany("INSERT OR REPLACE INTO price_state VALUES (?, ?, ?, ?, ?, ?)", states)
        run["status"] = "partial" if notes else "ok"
        run["message"] = "; ".join(notes) or None
        log_run(conn, run)
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    return run


def log_run(conn, run):
    run = {**run, "finished_at": to_iso(utc_now())}
    conn.execute(f"INSERT INTO collector_runs ({', '.join(run)}) "
                 f"VALUES ({', '.join('?' * len(run))})", list(run.values()))


# --- command line ---------------------------------------------------------

def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--db", default=DEFAULT_DB)
    p.add_argument("--from-file", metavar="PATH",
                   help="ingest full_<fuel id>.json[.gz], or a folder of them")
    p.add_argument("--seen-at", metavar="UTC",
                   help="with --from-file: when it was taken, e.g. 2026-12-15T13:40:35Z")
    p.add_argument("--dump-raw", metavar="FILE", help="save the first 50 raw rows")
    p.add_argument("--save-raw", metavar="DIR", help="save the full raw snapshot")
    args = p.parse_args(argv)
    if args.seen_at and not args.from_file:
        p.error("--seen-at only makes sense with --from-file")
    if args.seen_at:
        try:
            from_iso(args.seen_at)
        except ValueError:
            p.error("--seen-at must look like 2026-12-15T13:40:35Z")

    conn = connect(args.db)
    started = utc_now()
    source = str(args.from_file or "live")
    if not args.from_file:
        last = conn.execute("SELECT MAX(started_at) FROM collector_runs "
                            "WHERE source = 'live'").fetchone()[0]
        if last and started - from_iso(last) < MIN_INTERVAL:
            print(f"Skipped: the last live run started at {last}, under "
                  f"{MIN_INTERVAL.seconds // 60} minutes ago.")
            return 0
    try:
        fetches = load_snapshot(args.from_file) if args.from_file else fetch_live(DgegClient())
        if args.save_raw:
            save_snapshot(fetches, args.save_raw)
        if args.dump_raw:
            rows = [r for f in fetches for r in f.rows][:50]
            Path(args.dump_raw).write_text(
                json.dumps(rows, ensure_ascii=False, indent=1), "utf-8")
        run = store(conn, fetches, args.seen_at or to_iso(utc_now()), source, to_iso(started))
    except Exception as exc:
        log_run(conn, dict(started_at=to_iso(started), seen_at=to_iso(utc_now()),
                           source=source, status="error", message=str(exc)))
        print(f"Collector failed: {exc}", file=sys.stderr)
        return 1
    print(", ".join(f"{k}={v}" for k, v in run.items() if v is not None))
    return 0


if __name__ == "__main__":
    sys.exit(main())
