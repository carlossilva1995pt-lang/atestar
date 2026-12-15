"""Weekly job: opening hours, services and payment methods for each station.

About 3,200 slow requests for the whole country (over an hour). Each station is
saved as it arrives, so an interrupted run simply continues next time.
"""
import argparse
import json
import sys
from datetime import timedelta

from common import DEFAULT_DB, DgegClient, DgegError, clean, connect, to_iso, utc_now

MAX_CONSECUTIVE_FAILURES = 10
# Slightly under 7 days, so a weekly cron does not skip stations that were
# refreshed a few minutes later in the previous run.
MAX_AGE = timedelta(days=6, hours=12)

HOURS = {"hours_weekday": "DiasUteis", "hours_saturday": "Sabado",
         "hours_sunday": "Domingo", "hours_holiday": "Feriado"}


def names(items):
    """[{'Descritivo': 'WC', ...}] -> JSON list of names, or None if absent."""
    if not isinstance(items, list):
        return None
    found = [clean(i.get("Descritivo")) for i in items if isinstance(i, dict)]
    return json.dumps([n for n in found if n], ensure_ascii=False)


def parse_details(result):
    def section(key):
        value = result.get(key)
        return value if isinstance(value, dict) else {}
    details = {ours: clean(section("HorarioPosto").get(theirs))
               for ours, theirs in HOURS.items()}
    details.update(access=clean(result.get("Utilizacao")),
                   direction=clean(section("Morada").get("Sentido")),
                   services=names(result.get("Servicos")),
                   payment_methods=names(result.get("MeiosPagamento")))
    return details


def stations_due(conn, now, limit=None):
    """Stations still listed by DGEG: never-enriched first, then the oldest."""
    return [r[0] for r in conn.execute(
        "SELECT station_id FROM stations s WHERE (details_updated_at IS NULL OR "
        "details_updated_at < ?) AND EXISTS (SELECT 1 FROM current_prices c "
        "WHERE c.station_id = s.station_id) "
        "ORDER BY details_updated_at IS NOT NULL, details_updated_at, station_id LIMIT ?",
        (to_iso(now - MAX_AGE), -1 if limit is None else limit))]


def enrich(conn, client, limit=None, now=None):
    """Returns (updated, failed)."""
    updated = failed = streak = 0
    for sid in stations_due(conn, now or utc_now(), limit):
        try:
            result = client.get("GetDadosPosto", id=sid)
            if not isinstance(result, dict):
                raise DgegError(f"station {sid}: no details")
        except DgegError as exc:
            failed, streak = failed + 1, streak + 1
            print(f"Station {sid}: {exc}", file=sys.stderr)
            if streak >= MAX_CONSECUTIVE_FAILURES:
                print("Too many failures in a row, stopping.", file=sys.stderr)
                break
            continue
        streak = 0
        details = parse_details(result)
        sets = ", ".join(f"{k} = COALESCE(?, {k})" for k in details)
        conn.execute(f"UPDATE stations SET {sets}, details_updated_at = ? "
                     "WHERE station_id = ?",
                     [*details.values(), to_iso(now or utc_now()), sid])
        updated += 1
    return updated, failed


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--db", default=DEFAULT_DB)
    p.add_argument("--limit", type=int, help="at most N stations")
    p.add_argument("--delay", type=float, default=1.2, help="seconds between requests (min 1)")
    args = p.parse_args(argv)
    updated, failed = enrich(connect(args.db), DgegClient(delay=max(1.0, args.delay)), args.limit)
    print(f"updated={updated}, failed={failed}")
    return 1 if failed and not updated else 0


if __name__ == "__main__":
    sys.exit(main())
