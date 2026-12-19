"""Whether the news expects fuel prices to go up or down next Monday. Direction only, no figure."""
from datetime import timedelta

from .data import LISBON

FUELS = {2101: "gasoleo", 3201: "gasolina"}


def next_monday(now):
    day = now.astimezone(LISBON).date()
    return day + timedelta(days=7 - day.weekday())


def outlook(trends, now):
    """-> {"week", "state", "fuels", "sources", "updated_at"}.

    state: "up", "down" or "same" when both fuels go that way; "split" when they differ;
    "mixed" when the news does not agree; "waiting" before any article about next Monday.
    """
    week = next_monday(now).isoformat()
    rows = [r for r in trends if r["week"] == week and r["fuel"] in FUELS]
    fuels = {FUELS[r["fuel"]]: r["direction"] for r in rows}
    clear = {d for d in fuels.values() if d != "mixed"}
    if not rows:
        state = "waiting"
    elif not clear:
        state = "mixed"
    elif len(clear) == 1 and len(fuels) == 2 and "mixed" not in fuels.values():
        state = clear.pop()
    else:
        state = "split"
    sources, seen = [], {}
    for r in rows:
        for s in r["sources"]:
            if s["url"] not in seen:
                seen[s["url"]] = dict(s)
                sources.append(seen[s["url"]])
            elif seen[s["url"]].get("direction") != s.get("direction"):
                seen[s["url"]]["direction"] = "mixed"   # one way for one fuel, another for the other
    return dict(week=week, state=state, fuels=fuels, sources=sources,
                publishers=sorted({s["publisher"] for s in sources}),
                updated_at=max((r["updated_at"] for r in rows), default=None))
