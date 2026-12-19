"""Fuel tax (ISP) rates from the Diário da República, and the euro-dollar rate.

    python taxes.py [--db PATH]

Hourly. Reads today's Série I feed, one small request. When it lists a portaria that
fixes the ISP for petrol and diesel in mainland Portugal and is not stored yet, the
PDF is downloaded, the rates are read and checked, and they go into `isp_rates`.
The site reads that table from the hourly price database. A portaria that cannot be
read safely is not used: it goes to a GitHub issue for Carlos instead.

The feed only lists the latest day, so a portaria missed for a whole day is not
found again; the Preço screen then says the rate may be out of date.

Reading PDFs needs `pip install -r requirements-taxes.txt`. It is installed only
when needed: without it, a new portaria makes this exit with code 10.
"""
import argparse
import io
import os
import re
import sys
import unicodedata
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date

from common import DEFAULT_DB, LISBON, USER_AGENT, connect, lisbon_today, to_iso, utc_now

FEED = "https://files.diariodarepublica.pt/rss/serie1.xml"
PAGES = "https://files.diariodarepublica.pt/rss/serie1-html.xml"
ECB = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml"
NEEDS_READER = 10
# Sure signs of the weekly portaria. Other ISP rules (heating oil, islands) do not match.
SUBJECT = "taxas unitárias do imposto sobre os produtos petrolíferos"

MONTHS = {m: i for i, m in enumerate(
    "janeiro fevereiro março abril maio junho julho agosto setembro outubro novembro dezembro".split(), 1)}
# Limits a real rate has stayed well within; anything outside is a misreading.
RANGE = dict(gasolina=(300, 900), gasoleo=(200, 800), road=(0, 200), discount=(0, 300), relief=(0, 0.6))
MAX_WEEKLY_CHANGE = 100  # euros per 1000 litres, 10 cents a litre
# rate + discount is the rate without the discount. It stays put while the discount moves.
SAME_FULL_RATE = 0.05

class Unreadable(Exception):
    """The portaria could not be read safely."""


def fetch(url, timeout=30):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


# --- the feed ---------------------------------------------------------------

def portarias(xml):
    """ISP portarias in a Série I feed: [{title, pdf}]."""
    found = {}
    for item in ET.fromstring(xml).iter("item"):
        title = (item.findtext("title") or "").strip()
        text = (item.findtext("description") or "")
        link = (item.findtext("link") or "").strip()
        if title.startswith("Portaria") and SUBJECT in text.lower() and link.endswith(".pdf"):
            found.setdefault(title, dict(title=title, pdf=link))
    return list(found.values())


def page_links(xml):
    """Title -> the portaria's page, from the feed that links to pages."""
    return {(i.findtext("title") or "").strip(): (i.findtext("link") or "").strip()
            for i in ET.fromstring(xml).iter("item")}


def pdf_text(data):
    try:
        import pypdf
    except ImportError:
        raise SystemExit(NEEDS_READER)
    return "\n".join(page.extract_text() or "" for page in pypdf.PdfReader(io.BytesIO(data)).pages)


# --- reading a portaria -------------------------------------------------------

def tidy(text):
    text = unicodedata.normalize("NFC", text).replace("\xa0", " ")
    # Running heads land in the middle of sentences when a page breaks.
    text = re.sub(r"\s\d/\d\s+Portaria n\.º [\w/-]+\s+\d\d-\d\d-\d{4}\s+N\.º \d+\s+(SUPLEMENTO\s+)?1\.ª série\s", " ", text)
    return re.sub(r"\s+", " ", text)


def number(text):
    return float(text.replace(".", "").replace(",", "."))


def one(pattern, text, what):
    found = re.findall(pattern, text, re.I)
    if len(found) != 1:
        raise Unreadable(f"{what}: found {len(found)} times")
    return found[0]


def read(text):
    """The rates in a portaria's text. Raises Unreadable if anything is unclear."""
    t = tidy(text)
    euros = r"(\d{1,3}(?:\.\d{3})*,\d{2}|\d+)\s*€"
    rates = re.findall(r"A taxa do ISP aplicável, no continente, (à gasolina|ao gasóleo)\b.{0,200}?é fixada no valor de "
                       + euros + r" por 1000 litros\..{0,250}?integra a consignação de serviço rodoviário,? no\b"
                       r".{0,150}?valor de " + euros + " por 1000 litros", t, re.I)
    found = {("gasolina" if "gasolina" in fuel else "gasoleo"): (number(rate), number(road)) for fuel, rate, road in rates}
    if len(rates) != 2 or set(found) != {"gasolina", "gasoleo"}:
        raise Unreadable(f"rates for petrol and diesel: found {len(rates)}")
    # The heading; the text also cites the portaria it replaces.
    names = re.findall(r"(Portaria n\.º [\w/-]+, de \d{1,2} de [a-zç]+) Sumário:", t) or \
        re.findall(r"(Portaria n\.º [\w/-]+, de \d{1,2} de [a-zç]+)", t)[:1]
    if len(names) != 1:
        raise Unreadable(f"name: found {len(names)} times")
    result = dict(name=names[0])
    for kind, (rate, road) in found.items():
        result[kind], result[f"road_{kind}"] = rate, road

    discount = re.findall(r"ISP aplicável, no continente, (ao gasóleo rodoviário e à gasolina sem chumbo|à gasolina sem "
                          r"chumbo e ao gasóleo rodoviário) são de " + euros + " e de " + euros, t, re.I)
    if len(discount) > 1:
        raise Unreadable("discount: found more than once")
    if discount:
        order, first, second = discount[0]
        a, b = number(first), number(second)
        result["discount_gasoleo"], result["discount_gasolina"] = (a, b) if order.lower().startswith("ao gasóleo") else (b, a)
    elif re.search(r"desconto", t, re.I):
        raise Unreadable("mentions a discount but its amounts were not found")
    else:
        result["discount_gasoleo"] = result["discount_gasolina"] = 0.0

    relief = {k: re.findall(name + r": (\d+,\d{3}) €", t) for k, name in
              (("gasolina", "Gasolina sem chumbo"), ("gasoleo", "Gasóleo rodoviário"))}
    if any(len(v) > 1 for v in relief.values()) or (bool(relief["gasolina"]) != bool(relief["gasoleo"])):
        raise Unreadable("«Redução do ISP+IVA» unclear")
    for kind, values in relief.items():
        result[f"relief_{kind}"] = number(values[0]) if values else None

    day, month, year = one(r"entra em vigor no dia (\d{1,2}) de ([a-zç]+) de (\d{4})", t, "start date")
    if month.lower() not in MONTHS:
        raise Unreadable(f"start date: unknown month {month}")
    result["starts"] = date(int(year), MONTHS[month.lower()], int(day)).isoformat()
    return result


def check(rates, previous, published):
    """Problems that stop the rates being used, and notes worth a look."""
    stop, notes = [], []
    for kind in ("gasolina", "gasoleo"):
        for key, limits in ((kind, RANGE[kind]), (f"road_{kind}", RANGE["road"]),
                            (f"discount_{kind}", RANGE["discount"]), (f"relief_{kind}", RANGE["relief"])):
            value = rates[key]
            if value is not None and not limits[0] <= value <= limits[1]:
                stop.append(f"{key} = {value} is outside {limits}")
        if rates[f"road_{kind}"] >= rates[kind]:
            stop.append(f"road share of {kind} is not smaller than the rate")
    starts = date.fromisoformat(rates["starts"])
    if published and not -3 <= (starts - published).days <= 60:
        stop.append(f"starts {starts}, published {published}")
    if previous:
        for kind in ("gasolina", "gasoleo"):
            if abs(rates[kind] - previous[kind]) > MAX_WEEKLY_CHANGE:
                stop.append(f"{kind} moves from {previous[kind]} to {rates[kind]}")
            full, before = rates[kind] + rates[f"discount_{kind}"], previous[kind] + previous[f"discount_{kind}"]
            if abs(full - before) > SAME_FULL_RATE:
                notes.append(f"{kind}: rate plus discount was {before:.2f} and is now {full:.2f} €/1000 L")
        if previous["starts"] >= rates["starts"]:
            stop.append(f"starts {rates['starts']}, not after the last one ({previous['starts']})")
    return stop, notes


# --- storing ------------------------------------------------------------------

def latest(conn):
    row = conn.execute("SELECT * FROM isp_rates ORDER BY starts DESC LIMIT 1").fetchone()
    return dict(row) if row else None


def known(conn, name):
    """`name` as the feed gives it: 'Portaria n.º 579-A/2026/1'."""
    return conn.execute("SELECT 1 FROM isp_rates WHERE name = ? OR name LIKE ? UNION ALL "
                        "SELECT 1 FROM isp_rejected WHERE name = ?", (name, f"{name},%", name)).fetchone() is not None


def published_on(title):
    found = re.search(r"de (\d{4}-\d{2}-\d{2})$", title)
    return date.fromisoformat(found.group(1)) if found else None


def short_name(title):
    return title.split("  -  ")[0].strip()


def save(conn, rates, url, now):
    conn.execute("""INSERT OR REPLACE INTO isp_rates VALUES
        (:starts, :name, :url, :gasolina, :gasoleo, :road_gasolina, :road_gasoleo,
         :discount_gasolina, :discount_gasoleo, :relief_gasolina, :relief_gasoleo, :found_at)""",
                 dict(rates, url=url, found_at=to_iso(now)))


def report(github, title, lines):
    if github is None:
        print(f"{title}\n" + "\n".join(lines), file=sys.stderr)
        return None
    try:
        return github.create(title, "\n".join(lines))
    except OSError as exc:
        print(f"could not open an issue: {exc}", file=sys.stderr)
        return None


def step_isp(conn, now, get=fetch, github=None, read_pdf=pdf_text):
    """Returns a line saying what happened."""
    new = [p for p in portarias(get(FEED)) if not known(conn, short_name(p["title"]))]
    if not new:
        return "no new ISP portaria"
    try:
        pages = page_links(get(PAGES))
    except (OSError, ET.ParseError):
        pages = {}
    done = []
    for p in new:
        name, url = short_name(p["title"]), pages.get(p["title"]) or p["pdf"]
        previous = latest(conn)
        try:
            rates = read(read_pdf(get(p["pdf"])))
            if not rates["name"].startswith(f"{name},"):
                raise Unreadable(f"the text is about {rates['name']}")
            stop, notes = check(rates, previous, published_on(p["title"]))
        except (Unreadable, OSError, ValueError) as exc:
            stop, notes, rates = [str(exc)], [], None
        if stop:
            issue = report(github, f"ISP rates not used: {name}", [
                f"The hourly job found [{name}]({url}) but did not use it:", ""]
                + [f"- {s}" for s in stop]
                + ["", "Until new rates are added, the Preço screen shows the last ones with a warning. "
                   "Add them by hand to `backend/taxes.json` if they are right."])
            conn.execute("INSERT OR REPLACE INTO isp_rejected VALUES (?, ?, ?)", (name, "; ".join(stop), issue))
            done.append(f"{name}: not used ({'; '.join(stop)})")
            continue
        save(conn, rates, url, now)
        if notes:
            report(github, f"ISP rates used, worth a look: {name}", [
                f"[{name}]({url}) was read and is on the site from {rates['starts']}, but:", ""]
                + [f"- {n}" for n in notes] + ["", "This is normal if the full rate itself changed."])
        done.append(f"{name}: petrol {rates['gasolina']}, diesel {rates['gasoleo']} from {rates['starts']}")
    return "; ".join(done)


def ecb_rate(xml):
    root = ET.fromstring(xml)
    for cube in root.iter():
        if cube.get("currency") == "USD":
            day = next(c.get("time") for c in root.iter() if c.get("time"))
            return day, float(cube.get("rate"))
    raise ValueError("no dollar rate")


def expected_rate_day(now):
    """The last day the ECB should have published: working days, at about 16:00 in Lisbon."""
    day = lisbon_today(now)
    if now.astimezone(LISBON).hour < 16:
        day = date.fromordinal(day.toordinal() - 1)
    while day.weekday() >= 5:
        day = date.fromordinal(day.toordinal() - 1)
    return day


def step_exchange(conn, now, get=fetch):
    last = conn.execute("SELECT MAX(date) FROM exchange_rates").fetchone()[0]
    if last and last >= expected_rate_day(now).isoformat():
        return "exchange rate up to date"
    day, usd = ecb_rate(get(ECB))
    if not 0.5 < usd < 2:
        raise ValueError(f"unlikely rate: 1 € = {usd} US$")
    conn.execute("INSERT OR REPLACE INTO exchange_rates VALUES (?, ?)", (day, usd))
    return f"1 € = {usd} US$ on {day}"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--db", default=str(DEFAULT_DB))
    args = parser.parse_args(argv)
    conn = connect(args.db)
    now = utc_now()
    github = None
    if os.environ.get("GH_TOKEN") and os.environ.get("GITHUB_REPOSITORY"):
        import review
        github = review.GitHub()
    failed = False
    for step in (lambda: step_isp(conn, now, github=github), lambda: step_exchange(conn, now)):
        try:
            print(step())
        except (OSError, ValueError, ET.ParseError) as exc:
            print(f"failed: {exc}", file=sys.stderr)
            failed = True
    conn.close()
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
