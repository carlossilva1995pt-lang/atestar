"""Weekly price outlook: what Portuguese news expects pump prices to do next Monday.

    python outlook.py              one step; safe to run every hour
    python outlook.py --dry-run    search and read, print the result, save nothing

Thursday 12:00 to Sunday it looks for articles (at most every 2 hours), has a model read
them and compares the publishers. On Monday and Tuesday it measures what really happened,
from our own price log. Nothing here is shown on the site yet.
"""
import argparse
import json
import os
import sqlite3
import sys
from datetime import datetime, time, timedelta
from statistics import mean, median

import consensus
import review
from articles import ArticleError, Reader
from common import (DEFAULT_DB, LISBON, clean, connect, from_iso, lisbon_today, to_iso, utc_now)
from daily import SUSPECT_SHARE
from discover import discover, load_sources
from extract import ModelError, ModelUnavailable, OpenAI, extract

FUELS = {2101: "gasoleo_simples", 3201: "gasolina_95"}
SEARCH_EVERY = timedelta(minutes=110)
MAX_PER_RUN, MAX_PER_WEEK, MAX_TRIES = 15, 60, 3  # so a fault cannot run up a bill
ISSUE_FROM = (4, time(18))  # Friday 18:00
MIN_STATIONS = 500  # for a national average worth publishing


def local(day, hour=0, minute=0):
    return datetime.combine(day, time(hour, minute), tzinfo=LISBON)


def next_monday(now):
    day = lisbon_today(now)
    return day + timedelta(days=7 - day.weekday())


def searching(now):
    here = now.astimezone(LISBON)
    return here.weekday() > 3 or (here.weekday() == 3 and here.hour >= 12)


def week_row(conn, week):
    conn.execute("INSERT OR IGNORE INTO outlook_weeks (week) VALUES (?)", (week.isoformat(),))
    return conn.execute("SELECT * FROM outlook_weeks WHERE week = ?",
                        (week.isoformat(),)).fetchone()


# --- Thursday to Sunday ---------------------------------------------------

def search(conn, week, now, reader, model, sources=None):
    """Find and read new articles. Returns what went wrong, as text for the reviewer."""
    key = week.isoformat()
    found, problems = discover(reader, local(week - timedelta(days=5)), now, sources)
    conn.executemany(
        "INSERT OR IGNORE INTO news_items (url, publisher, title, published_at, week, status) "
        "VALUES (?, ?, ?, ?, ?, 'new')",
        [(i["url"], i["publisher"], i["title"], to_iso(i["published"]), key) for i in found])
    used = conn.execute("SELECT COALESCE(SUM(tries), 0) FROM news_items WHERE week = ?",
                        (key,)).fetchone()[0]
    waiting = conn.execute(
        "SELECT * FROM news_items WHERE week = ? AND tries < ? AND status IN ('new', 'failed') "
        "ORDER BY tries, published_at DESC", (key, MAX_TRIES)).fetchall()
    allowed = min(MAX_PER_RUN, MAX_PER_WEEK - used)
    if used + len(waiting) > MAX_PER_WEEK:
        problems.append(f"the weekly limit of {MAX_PER_WEEK} article reads was reached")
    for item in waiting[:max(0, allowed)]:
        status, note, facts = "read", None, None
        try:
            facts = extract(reader.read(item["url"]), model)
        except ArticleError as error:
            status, note = "failed", str(error)
            if "robots.txt" in note or "subscribers" in note:
                status = "skipped"
        except ModelUnavailable as error:
            # Not the article's fault: leave it for the next search.
            problems.append(f"the AI service could not be used: {error}")
            break
        except ModelError as error:
            status, note = "failed", str(error)
            problems.append(f"the AI could not read an article: {error}")
        conn.execute("UPDATE news_items SET status = ?, note = ?, facts = ?, model = ?, "
                     "tries = tries + 1 WHERE url = ?",
                     (status, clean(note), facts and json.dumps(facts, ensure_ascii=False),
                      getattr(model, "model", None), item["url"]))
    conn.execute("UPDATE outlook_weeks SET searched_at = ?, problems = ? WHERE week = ?",
                 (to_iso(now), json.dumps(list(dict.fromkeys(problems)), ensure_ascii=False), key))
    return problems


def evidence(conn, week, sources=None):
    """This week's forecasts, ready for consensus.decide()."""
    groups = {s["publisher"]: s.get("group", s["publisher"])
              for s in (sources if sources is not None else load_sources())}
    items = []
    for row in conn.execute("SELECT * FROM news_items WHERE week = ? AND status = 'read' "
                            "ORDER BY published_at", (week.isoformat(),)):
        facts = json.loads(row["facts"])
        if facts["is_forecast"] and facts["effective_date"] == week.isoformat():
            items.append({"publisher": row["publisher"], "title": row["title"], "url": row["url"],
                          "published": row["published_at"], "facts": facts,
                          "group": groups.get(row["publisher"], row["publisher"])})
    return items


def saved_outlook(conn, week):
    return {r["fuel"]: dict(r) for r in conn.execute(
        "SELECT * FROM weekly_outlook WHERE week = ?", (week.isoformat(),))}


def save(conn, week, fuel, decision, status, now):
    conn.execute("INSERT OR REPLACE INTO weekly_outlook VALUES (?, ?, ?, ?, ?, ?, ?)",
                 (week.isoformat(), fuel, decision["cents"], decision["tax"], status,
                  json.dumps(decision["sources"], ensure_ascii=False), to_iso(now)))


def apply_automatic(conn, week, decisions, now):
    """Store what the publishers agree on, without undoing a person's decision.

    An approved figure from before the tax adjustment gives way to an agreed one from after it.
    """
    saved = saved_outlook(conn, week)
    for fuel, d in decisions.items():
        old = saved.get(fuel)
        by_hand = old and old["status"] != "auto"
        if d["agreed"]:
            newer = old and old["status"] == "approved" and (old["tax"], d["tax"]) == ("before", "after")
            same = old and (old["cents"], old["tax"]) == (d["cents"], d["tax"]) \
                and json.loads(old["sources"]) == d["sources"]
            if (not by_hand or newer) and not same:
                save(conn, week, fuel, d, "auto", now)
        elif old and not by_hand:
            # New articles broke the agreement: withdraw it until it is reviewed.
            conn.execute("DELETE FROM weekly_outlook WHERE week = ? AND fuel = ?",
                         (week.isoformat(), fuel))


def save_trend(conn, week, items, rejected, now):
    """The direction the site shows. Kept even while the figure waits for review."""
    for fuel, name in FUELS.items():
        found = None if rejected else consensus.trend(items, name)
        key = (week.isoformat(), fuel)
        if found is None:
            conn.execute("DELETE FROM weekly_trend WHERE week = ? AND fuel = ?", key)
            continue
        sources = json.dumps(found["sources"], ensure_ascii=False)
        old = conn.execute("SELECT direction, sources FROM weekly_trend WHERE week = ? AND fuel = ?",
                           key).fetchone()
        if not old or (old["direction"], old["sources"]) != (found["direction"], sources):
            conn.execute("INSERT OR REPLACE INTO weekly_trend VALUES (?, ?, ?, ?, ?)",
                         (*key, found["direction"], sources, to_iso(now)))


def apply_command(conn, week, text, decisions, now):
    """Carry out one comment. Returns the reply, or None if it was not a command."""
    command, values = review.parse_command(text)
    key = week.isoformat()
    if command is None:
        return ("I did not understand that, so nothing changed. Write `approve`, `reject`, or a "
                "figure with its sign, such as `diesel +2.0`.")
    if command == "reject":
        conn.execute("DELETE FROM weekly_outlook WHERE week = ?", (key,))
        conn.execute("UPDATE outlook_weeks SET rejected = 1 WHERE week = ?", (key,))
        return "Rejected. Nothing will be used for this week."
    if command == "approve":
        chosen = {f: d for f, d in decisions.items() if d["cents"] is not None}
        if not chosen:
            return "There is no figure to approve yet."
        status = "approved"
    else:
        chosen = {f: {**decisions[f], "cents": c} for f, c in values.items()}
        status = "manual"
    conn.execute("UPDATE outlook_weeks SET rejected = 0 WHERE week = ?", (key,))
    for fuel, decision in chosen.items():
        save(conn, week, fuel, decision, status, now)
    return "Saved: " + ", ".join(f"{review.NAMES[f].lower()} {review.cents(d['cents'])}"
                                 for f, d in chosen.items()) + "."


def step_review(conn, week, now, github, sources=None):
    """Work out the result, carry out comments and keep the issue up to date."""
    row = week_row(conn, week)
    items = evidence(conn, week, sources)
    decisions = {fuel: consensus.decide(items, name) for fuel, name in FUELS.items()}
    if github and row["issue"]:
        for number, text in github.commands(row["issue"], row["last_comment"]):
            reply = apply_command(conn, week, text, decisions, now)
            conn.execute("UPDATE outlook_weeks SET last_comment = ? WHERE week = ?",
                         (number, week.isoformat()))
            github.comment(row["issue"], reply)
        row = week_row(conn, week)
    if not row["rejected"]:
        apply_automatic(conn, week, decisions, now)
    save_trend(conn, week, items, bool(row["rejected"]), now)
    here = now.astimezone(LISBON)
    if github and (row["issue"] or (here.weekday(), here.time()) >= ISSUE_FROM):
        text = review.body(week, decisions, saved_outlook(conn, week), items,
                           json.loads(row["problems"] or "[]"), bool(row["rejected"]))
        if not row["issue"]:
            number = github.create(f"Price outlook for {week:%d/%m/%Y}", text)
            conn.execute("UPDATE outlook_weeks SET issue = ? WHERE week = ?",
                         (number, week.isoformat()))
        elif text != row["body"]:
            github.edit(row["issue"], body=text)
        conn.execute("UPDATE outlook_weeks SET body = ? WHERE week = ?", (text, week.isoformat()))
    return decisions


# --- Monday and Tuesday ---------------------------------------------------

def prices_at(conn, fuel, when):
    """{station: price} as the price log had it at one moment."""
    return {r["station_id"]: r["price"] for r in conn.execute(
        "SELECT station_id, price, MAX(valid_from) FROM price_changes "
        "WHERE fuel = ? AND valid_from <= ? GROUP BY station_id", (fuel, to_iso(when)))
        if r["price"] is not None}


def actual_change(conn, week, fuel, until):
    """Average change from Friday 20:00 to `until`, over stations with a price at both times."""
    start = local(week - timedelta(days=3), 20)
    first = conn.execute("SELECT MIN(seen_at) FROM collector_runs "
                         "WHERE status != 'error'").fetchone()[0]
    if not first or from_iso(first) > start:
        return None  # our history does not reach back that far
    before, after = prices_at(conn, fuel, start), prices_at(conn, fuel, until)
    both = before.keys() & after.keys()
    for prices in (before, after):
        if both:
            middle = median(prices[s] for s in both)
            both = {s for s in both if abs(prices[s] / middle - 1) <= SUSPECT_SHARE}
    if len(both) < MIN_STATIONS:
        return None
    a, b = mean(before[s] for s in both), mean(after[s] for s in both)
    return {"cents": round((b - a) * 100, 2), "before": round(a, 5), "after": round(b, 5),
            "n_stations": len(both)}


def measure(conn, week, now):
    """Provisional from Monday 12:00, confirmed from Tuesday 12:00. Returns True if confirmed."""
    final = local(week + timedelta(days=1), 12)
    if now < local(week, 12):
        return False
    status = "confirmed" if now >= final else "provisional"
    until = min(now, final)
    # The log must reach that moment: a missed collection would look like "no change".
    last = conn.execute("SELECT MAX(seen_at) FROM collector_runs WHERE status = 'ok'").fetchone()[0]
    if not last or from_iso(last) < until - timedelta(hours=3):
        return False
    done = 0
    for fuel in FUELS:
        result = actual_change(conn, week, fuel, until)
        if result:
            conn.execute("INSERT OR REPLACE INTO weekly_actuals VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                         (week.isoformat(), fuel, result["cents"], result["before"],
                          result["after"], result["n_stations"], status, to_iso(now)))
            done += 1
    return status == "confirmed" and done == len(FUELS)


def finish(conn, week, github):
    """Tell the issue what really happened, and close it."""
    row = week_row(conn, week)
    if not github or not row["issue"] or row["closed"]:
        return
    expected = saved_outlook(conn, week)
    lines = ["What really happened (Friday evening to Tuesday noon, our own prices):", ""]
    for r in conn.execute("SELECT * FROM weekly_actuals WHERE week = ? ORDER BY fuel",
                          (week.isoformat(),)):
        forecast = expected.get(r["fuel"])
        lines.append(f"- {review.NAMES[r['fuel']]}: **{review.cents(r['cents'])}**, expected "
                     f"{review.cents(forecast and forecast['cents'])}")
    github.comment(row["issue"], "\n".join(lines))
    github.edit(row["issue"], state="closed")
    conn.execute("UPDATE outlook_weeks SET closed = 1 WHERE week = ?", (week.isoformat(),))


# --- one step -------------------------------------------------------------

def step(conn, now, reader, model, github=None, sources=None, force=False):
    """Do whatever this hour calls for. Returns the week's decisions while searching."""
    monday = lisbon_today(now) - timedelta(days=lisbon_today(now).weekday())
    if lisbon_today(now) <= monday + timedelta(days=2):  # Monday to Wednesday
        confirmed = conn.execute("SELECT COUNT(*) FROM weekly_actuals WHERE week = ? AND "
                                 "status = 'confirmed'", (monday.isoformat(),)).fetchone()[0]
        if confirmed == len(FUELS) or measure(conn, monday, now):
            finish(conn, monday, github)
    if not (searching(now) or force):
        return None
    week = next_monday(now)
    last = week_row(conn, week)["searched_at"]
    if force or not last or now - from_iso(last) >= SEARCH_EVERY:
        search(conn, week, now, reader, model, sources)
    return step_review(conn, week, now, github, sources)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--db", default=DEFAULT_DB)
    p.add_argument("--dry-run", action="store_true",
                   help="work on a copy in memory, whatever the day, and print the review text")
    p.add_argument("--at", type=datetime.fromisoformat,
                   help="with --dry-run: pretend it is this Lisbon time")
    args = p.parse_args(argv)
    if args.at and not args.dry_run:
        p.error("--at goes with --dry-run")
    conn = connect(args.db)
    now, model = utc_now(), OpenAI()
    if args.dry_run:
        copy = sqlite3.connect(":memory:", isolation_level=None)
        conn.backup(copy)
        copy.row_factory = sqlite3.Row
        conn = copy
        if args.at:
            now = args.at.replace(tzinfo=LISBON).astimezone(utc_now().tzinfo)
    github = None
    if not args.dry_run and os.environ.get("GH_TOKEN") and os.environ.get("GITHUB_REPOSITORY"):
        github = review.GitHub()
    decisions = step(conn, now, Reader(), model, github, force=args.dry_run)
    if decisions is None:
        print("No search at this hour.")
        return 0
    if args.dry_run:
        week = next_monday(now)
        problems = json.loads(week_row(conn, week)["problems"] or "[]")
        print(review.body(week, decisions, saved_outlook(conn, week), evidence(conn, week), problems))
        print()
        for r in conn.execute("SELECT * FROM news_items ORDER BY published_at"):
            facts = json.loads(r["facts"]) if r["facts"] else {}
            print(f"{r['published_at']} {r['publisher']}: {facts.get('status', r['status'])} "
                  f"| {r['title'][:80]}{' | ' + r['note'] if r['note'] else ''}")
    for fuel, d in decisions.items():
        print(f"{review.NAMES[fuel]}: {review.cents(d['cents'])} ({d['tax']} tax), "
              f"{'agreed' if d['agreed'] else d['reason']}")
    print(f"{model.calls} requests, ${model.cost or 0:.4f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
