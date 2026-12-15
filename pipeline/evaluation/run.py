"""Accuracy test: let the model read the labelled articles and compare with the labels.

    python evaluation/run.py                 everything
    python evaluation/run.py --part tune     only the articles used to improve the prompt
    python evaluation/run.py --limit 5       a quick, cheap try
    python evaluation/run.py --details       also print every mistake

Uses paid requests (about $0.001 each). Answers are kept in .articles/, so running it again
with the same prompt and model costs nothing. Run it whenever the prompt or model changes.

A third of the articles are the "check" part: they are never used to improve the prompt, so
their score shows how it does on articles it was not adjusted to.
"""
import argparse
import hashlib
import json
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from articles import ArticleError, Reader  # noqa: E402
from extract import (EFFORT, MODEL, PROMPT, SCHEMA, ModelError, OpenAI, question,  # noqa: E402
                     validate)

CACHE = HERE.parent.parent / ".articles"
TARGET = 0.90
CLOSE = 0.2  # cents: "up to 3" and "2,86" in the same article both count as right
NAMES = {"forecast": "Is it a forecast?", "date": "Date it takes effect",
         "direction": "Direction (up or down)", "value": "Value in cents",
         "source": "Who made the forecast", "scope": "All stations or low-cost",
         "tax": "Before or after the tax change", "price": "Expected price",
         "extra": "No invented or extra figures"}


def part_of(url):
    return "check" if int(hashlib.sha256(url.encode()).hexdigest(), 16) % 3 == 0 else "tune"


# --- scoring --------------------------------------------------------------

def same_source(a, b):
    a, b = a.casefold(), b.casefold()
    groups = [("acp", "automóvel clu"), ("anarec", "revendedores de comb"), ("anecra",),
              ("contas",), ("sic",), ("cnn",), ("minuto",), ("gover", "minist"),
              ("sector", "setor", "market", "mercado"), ("publisher",)]
    return a == b or any(any(k in a for k in g) and any(k in b for k in g) for g in groups)


def same_value(label, found):
    return (label["cents_low"] is not None and found["cents_low"] is not None
            and abs(label["cents_low"] - found["cents_low"]) <= CLOSE
            and abs(label["cents_high"] - found["cents_high"]) <= CLOSE)


def _by_fuel(items):
    return {i["fuel"]: i for i in items}


def closeness(label, found):
    """How well an extracted estimate fits a labelled one."""
    theirs = _by_fuel(found["changes"])
    score = 0.0
    for change in label["changes"]:
        other = theirs.get(change["fuel"])
        if other:
            score += 1 * (other["direction"] == change["direction"])
            score += 4 * same_value(change, other)
    if score:
        score += 2 * same_source(label["source"], found["source"])
        score += 1 * (label["scope"] == found["scope"])
        score += 1 * (label["includes_tax_change"] == found["includes_tax_change"])
    return score


def pair(labels, found):
    """Match each labelled estimate with at most one extracted one, best fit first."""
    ranked = sorted(((closeness(a, b), i, j) for i, a in enumerate(labels)
                     for j, b in enumerate(found)), key=lambda r: (-r[0], r[1], r[2]))
    pairs, used = {}, set()
    for score, i, j in ranked:
        if score > 0 and i not in pairs and j not in used:
            pairs[i] = j
            used.add(j)
    return [(a, found[pairs[i]] if i in pairs else None) for i, a in enumerate(labels)], \
           [b for j, b in enumerate(found) if j not in used]


def _known(estimate, change, labels):
    """True if this figure is labelled anywhere in the article (a repeat, not an invention)."""
    return any(other["fuel"] == change["fuel"] and other["direction"] == change["direction"]
               and (same_value(other, change) or other["cents_low"] is None
                    or change["cents_low"] is None)
               for label in labels for other in label["changes"])


def score(label, result):
    """-> list of (field, right?, explanation) for one article."""
    marks = [("forecast", result["is_forecast"] == label["is_forecast"],
              f"said {result['is_forecast']}")]
    if not label["is_forecast"]:
        return marks
    marks.append(("date", result["effective_date"] == label["effective_date"],
                  f"{result['effective_date']}, expected {label['effective_date']}"))
    pairs, rest = pair(label["estimates"], result["estimates"])
    for mine, found in pairs:
        theirs = _by_fuel(found["changes"]) if found else {}
        who = f"{mine['source']} ({mine['scope']})"
        for change in mine["changes"]:
            other = theirs.get(change["fuel"])
            got = other and (other["direction"], other["cents_low"], other["cents_high"])
            text = (f"{who} {change['fuel']}: got {got}, expected "
                    f"{change['direction']} {change['cents_low']} {change['cents_high']}")
            marks.append(("direction", bool(other) and other["direction"] == change["direction"],
                          text))
            if change["cents_low"] is not None:
                marks.append(("value", bool(other) and same_value(change, other), text))
            if other and change["cents_low"] is not None and not same_value(change, other):
                marks.append(("extra", _known(found, other, label["estimates"]), f"figure {got}"))
        if found:
            marks.append(("source", same_source(mine["source"], found["source"]),
                          f"{found['source']}, expected {mine['source']}"))
            marks.append(("scope", mine["scope"] == found["scope"],
                          f"{who}: {found['scope']}"))
            marks.append(("tax", mine["includes_tax_change"] == found["includes_tax_change"],
                          f"{who}: {found['includes_tax_change']}, "
                          f"expected {mine['includes_tax_change']}"))
            prices = _by_fuel(found["expected_prices"])
            for price in mine["expected_prices"]:
                other = prices.get(price["fuel"])
                marks.append(("price", bool(other) and
                              abs(other["euros_low"] - price["euros_low"]) < 0.0015 and
                              abs(other["euros_high"] - price["euros_high"]) < 0.0015,
                              f"{who} {price['fuel']}: {other}, expected {price['euros_low']}"))
    for found in rest:
        for change in found["changes"]:
            marks.append(("extra", _known(found, change, label["estimates"]),
                          f"{found['source']} {change}"))
    if not any(field == "extra" for field, _, _ in marks):
        marks.append(("extra", True, ""))
    return marks


# --- running --------------------------------------------------------------

def answer(article, model, cache=CACHE):
    """The model's raw answer, from the local copy when nothing has changed."""
    key = hashlib.sha256(json.dumps([model.model, model.effort, PROMPT, SCHEMA, question(article)],
                                    sort_keys=True).encode()).hexdigest()[:24]
    saved = cache / f"answer-{key}.json"
    if saved.exists():
        return json.loads(saved.read_text("utf-8"))
    raw = model.ask(PROMPT, question(article), SCHEMA)
    cache.mkdir(parents=True, exist_ok=True)
    saved.write_text(json.dumps(raw, ensure_ascii=False), "utf-8")
    return raw


def report(marks):
    """Print the table. True if direction and value both reach the target."""
    print(f"\n{'Field':<34}{'All':>14}{'Tune':>14}{'Check':>14}")
    reached = {}
    for field, name in NAMES.items():
        cells = []
        for part in (None, "tune", "check"):
            rows = [ok for p, f, ok in marks if f == field and part in (None, p)]
            cells.append(f"{sum(rows) / len(rows):>6.0%} {sum(rows)}/{len(rows)}" if rows else "-")
            if part is None and rows:
                reached[field] = sum(rows) / len(rows) >= TARGET
        print(f"{name:<34}" + "".join(f"{c:>14}" for c in cells))
    return all(reached.get(f, False) for f in ("direction", "value"))


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--model", default=MODEL)
    p.add_argument("--effort", default=EFFORT)
    p.add_argument("--part", choices=["tune", "check"])
    p.add_argument("--limit", type=int)
    p.add_argument("--details", action="store_true")
    args = p.parse_args(argv)
    labels = [a for a in json.loads((HERE / "articles.json").read_text("utf-8"))
              if args.part in (None, part_of(a["url"]))][:args.limit]
    model, reader = OpenAI(args.model, args.effort), Reader(CACHE)
    marks, mistakes, status, unread = [], defaultdict(list), defaultdict(int), 0
    for label in labels:
        try:
            article = reader.read(label["url"])
            result = validate(answer(article, model), article)
        except ArticleError as error:
            unread += 1
            print(f"not available any more: {error}")
            continue
        except ModelError as error:
            print(f"Stopped: {error}")
            return 2
        status[result["status"]] += 1
        for field, ok, text in score(label, result):
            marks.append((part_of(label["url"]), field, ok))
            if not ok:
                mistakes[label["url"]].append(f"{NAMES[field]} {text}")
        if result["problems"]:
            mistakes[label["url"]].append("to review: " + "; ".join(result["problems"]))
    if args.details:
        for url, lines in mistakes.items():
            print(f"\n{url} [{part_of(url)}]")
            print("\n".join(f"  - {line}" for line in lines))
    passed = report(marks)
    print(f"\n{len(labels) - unread} articles, {model.model}, effort {model.effort}: "
          + ", ".join(f"{n} {s}" for s, n in sorted(status.items())))
    cost = "price unknown" if model.cost is None else f"${model.cost:.4f}"
    print(f"{model.calls} new requests, {model.tokens_in} tokens in, {model.tokens_out} out, {cost}")
    print(f"Target of {TARGET:.0%} on direction and value: {'reached' if passed else 'NOT reached'}")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
