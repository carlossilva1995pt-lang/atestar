"""Decide the weekly forecast from what several publishers say. Pure functions, no network.

One article can carry a figure from before the government's fuel tax (ISP) adjustment and one
from after it. They are different numbers, so they are never mixed.
"""
from statistics import median

NEAR = 0.5  # cents: two publishers agree if they are this close
MIN_PUBLISHERS = 2


def votes(items, fuel):
    """Every estimate for all stations of one fuel: one entry per article and estimate."""
    found = []
    for item in items:
        facts = item["facts"]
        for estimate in facts["estimates"]:
            if estimate["scope"] != "average":
                continue
            for change in estimate["changes"]:
                if change["fuel"] != fuel:
                    continue
                low, high = change["cents_low"], change["cents_high"]
                found.append({
                    "group": item["group"], "publisher": item["publisher"], "title": item["title"],
                    "url": item["url"], "published": item["published"],
                    "origin": estimate["source"], "tax": estimate["includes_tax_change"],
                    "direction": change["direction"],
                    "cents": None if low is None else (low + high) / 2,
                    "usable": facts["status"] == "ok" and low is not None})
    return found


def latest(entries):
    """Keep each publisher's most recent article only."""
    newest = {}
    for v in entries:
        newest[v["group"]] = max(newest.get(v["group"], ""), v["published"])
    return [v for v in entries if v["published"] == newest[v["group"]]]


def agreement(entries):
    """-> (median, the entries behind it) or None.

    Needs two publishers in the same direction and close together, and more than half of
    all the publishers that gave a figure. One voice per publisher.
    """
    best = None
    usable = sorted((v for v in entries if v["usable"]), key=lambda v: v["cents"])
    for start in usable:
        near = [v for v in usable if 0 <= v["cents"] - start["cents"] <= NEAR + 1e-9
                and v["direction"] == start["direction"]]
        one_each = {}
        for v in near:
            one_each.setdefault(v["group"], v)
        chosen = list(one_each.values())
        spread = max(v["cents"] for v in chosen) - min(v["cents"] for v in chosen)
        if best is None or (len(chosen), -spread) > (len(best[0]), -best[1]):
            best = (chosen, spread)
    if best is None or len(best[0]) < MIN_PUBLISHERS:
        return None
    groups = {v["group"] for v in entries}
    if 2 * len(best[0]) <= len(groups):
        return None
    inside = {v["group"] for v in best[0]}
    # A publisher that only says the opposite is a real disagreement, whoever is right.
    against = [v for v in entries if v["group"] not in inside
               and {v["direction"], best[0][0]["direction"]} == {"up", "down"}]
    if against:
        return None
    return median(v["cents"] for v in best[0]), best[0]


def decide(items, fuel):
    """-> {"cents", "tax", "sources", "agreed", "reason"}; cents is None with no figures.

    When `agreed` is false, cents is only a suggestion for the person reviewing.
    """
    entries = votes(items, fuel)
    after = latest([v for v in entries if v["tax"] == "yes"])
    before = latest([v for v in entries if v["tax"] != "yes"])
    if after:
        # An article that does not mention the tax may still confirm an after-tax figure.
        groups = {v["group"] for v in after}
        support = [v for v in before if v["tax"] == "unknown" and v["usable"]
                   and v["group"] not in groups
                   and any(a["usable"] and abs(a["cents"] - v["cents"]) <= NEAR for a in after)]
        found = agreement(after + support)
        if found and any(v["tax"] == "yes" for v in found[1]):
            return _result(found, "after", True, None)
    found = agreement(before)
    if found:
        # Once anyone has the figure with the tax change, the older one is out of date.
        newer = [v for v in after if v["cents"] is not None]
        if all(abs(v["cents"] - found[0]) <= NEAR for v in newer):
            return _result(found, "before", True, None)
        return _result((median(v["cents"] for v in newer), newer), "after", False,
                       "only one publisher has counted the tax change"
                       if len({v["group"] for v in newer}) == 1 else "the publishers disagree")
    pool, tax = (after, "after") if any(v["cents"] is not None for v in after) else (before, "before")
    figures = [v for v in pool if v["cents"] is not None]
    if not figures:
        return {"cents": None, "tax": tax, "sources": [], "agreed": False,
                "reason": "no figures found"}
    if any(not v["usable"] for v in figures):
        reason = "an unusual figure needs a check"
    elif len({v["group"] for v in figures}) < MIN_PUBLISHERS:
        reason = "only one publisher"
    else:
        reason = "the publishers disagree"
    return _result((median(v["cents"] for v in figures), figures), tax, False, reason)


def _result(found, tax, agreed, reason):
    cents, chosen = found
    return {"cents": round(cents, 2), "tax": tax, "agreed": agreed, "reason": reason,
            "sources": [{k: v[k] for k in ("publisher", "title", "url", "origin", "cents")}
                        for v in chosen]}
