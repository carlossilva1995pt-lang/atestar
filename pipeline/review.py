"""The GitHub issue where the week's outlook is reviewed.

Anyone can comment on a public repository, so only the owner's comments count.
"""
import json
import os
import re
import urllib.request

from common import USER_AGENT

NAMES = {2101: "Diesel", 3201: "Petrol 95"}
MAX_CENTS = 60
HELP = """**To decide, write a comment with one of these:**
- `approve` to accept every suggested figure
- `diesel +2.0` or `petrol -0.5` to set a figure yourself (cents per litre; both can go in one comment)
- `reject` to publish nothing this week

Comments are read once an hour. Without an answer, only figures marked "agreed" are used."""

_VALUE = re.compile(r"(?i)\b(diesel|gas[oó]leo|petrol|gasolina)(?:\s*95)?\s*[:=]?\s*([+\-−–]?)\s*(\d+(?:[.,]\d+)?)(?![\d.,]*\d)")


def parse_command(text):
    """-> ("approve"|"reject", None), ("set", {fuel: cents}) or (None, None)."""
    lines = [l for l in text.splitlines() if not l.lstrip().startswith(">")]  # skip quotes
    text = "\n".join(lines).strip().strip("`").strip()
    word = text.casefold().rstrip(".! ")
    if word in ("approve", "approved", "aprovar", "aprovo"):
        return "approve", None
    if word in ("reject", "rejected", "rejeitar", "rejeito"):
        return "reject", None
    values = {}
    for name, sign, number in _VALUE.findall(text):
        cents = float(number.replace(",", "."))
        if cents > MAX_CENTS or (cents and not sign):
            return None, None  # a missing sign could mean either direction
        fuel = 2101 if name.casefold() in ("diesel", "gasóleo", "gasoleo") else 3201
        values[fuel] = cents if sign in ("", "+") else -cents
    return ("set", values) if values else (None, None)


def cents(value):
    return "no figure" if value is None else f"{value:+.1f} cents"


def _safe(text):
    """Headlines come from other sites: keep them from being read as Markdown or mentions."""
    return re.sub(r"([\\`*_\[\]<>|#])", r"\\\1", text).replace("@", "@​")


def body(week, decisions, saved, items, problems, rejected=False):
    lines = [f"Expected price change on Monday, {week:%d/%m/%Y}.", "",
             "| Fuel | Suggested | Tax (ISP) change | Result |", "|---|---|---|---|"]
    for fuel, name in NAMES.items():
        d, s = decisions[fuel], saved.get(fuel)
        if rejected:
            result = "rejected by you"
        elif s and s["status"] != "auto":
            result = f"set by you: {cents(s['cents'])}"
        elif d["agreed"]:
            result = "agreed, used automatically"
        else:
            result = f"**needs you**: {d['reason']}"
        tax = "" if d["cents"] is None else "counted" if d["tax"] == "after" else "not counted yet"
        lines.append(f"| {name} | {cents(d['cents'])} | {tax} | {result} |")
    lines += ["", HELP, "", "**What the articles say**", ""]
    for item in items:
        facts = item["facts"]
        lines.append(f"- {item['publisher']}: [{_safe(item['title'])}]({item['url']})")
        for e in facts["estimates"]:
            figures = ", ".join(
                f"{'diesel' if c['fuel'] == 'gasoleo_simples' else 'petrol'} "
                + (c["direction"] if c["cents_low"] is None else f"{c['cents_low']:+g}"
                   + (f" to {c['cents_high']:+g}" if c["cents_high"] != c["cents_low"] else ""))
                for c in e["changes"] if c["fuel"] != "gpl_auto")
            tax = {"yes": "tax change counted", "no": "tax change not counted",
                   "unknown": "tax change not mentioned"}[e["includes_tax_change"]]
            scope = ", low-cost stations only" if e["scope"] == "low_cost" else ""
            if figures:
                lines.append(f"  - {_safe(e['source'])}: {figures} ({tax}{scope})")
        if facts["problems"]:
            lines.append(f"  - To check: {_safe('; '.join(facts['problems']))}")
    if not items:
        lines.append("No forecasts found yet.")
    if problems:
        lines += ["", "**Problems in the last search**", ""] + [f"- {_safe(p)}" for p in problems]
    return "\n".join(lines)


class GitHub:
    """The few calls needed, with the token GitHub gives each workflow run."""

    def __init__(self, repo=None, token=None, opener=None):
        self.repo = repo or os.environ["GITHUB_REPOSITORY"]
        self.token = token or os.environ["GH_TOKEN"]
        self.owner = self.repo.split("/")[0]
        self.open = opener or self._open

    def _open(self, method, path, data=None):
        request = urllib.request.Request(
            f"https://api.github.com/repos/{self.repo}/{path}", method=method,
            data=json.dumps(data).encode() if data is not None else None,
            headers={"Authorization": f"Bearer {self.token}", "User-Agent": USER_AGENT,
                     "Accept": "application/vnd.github+json"})
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.load(response)

    def create(self, title, text):
        return self.open("POST", "issues", {"title": title, "body": text,
                                            "assignees": [self.owner]})["number"]

    def edit(self, issue, **fields):
        self.open("PATCH", f"issues/{issue}", fields)

    def comment(self, issue, text):
        self.open("POST", f"issues/{issue}/comments", {"body": text})

    def commands(self, issue, after):
        """The owner's comments newer than `after`: [(id, text)], oldest first."""
        found = self.open("GET", f"issues/{issue}/comments?per_page=100")
        return [(c["id"], c["body"] or "") for c in found
                if c["id"] > after and c["user"]["login"].casefold() == self.owner.casefold()]
