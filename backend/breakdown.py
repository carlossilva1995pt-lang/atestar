"""What a litre of fuel is made of: taxes set by law, and everything else.

The ISP comes from the portarias the hourly job reads from the Diário da República
(pipeline/taxes.py), stored with the prices, with backend/taxes.json as the fallback.
The other taxes are in that file. The price is DGEG's: today's simple average of the country's
stations, never changed. Whatever is left after the taxes is the fuel itself,
transport, storage, reserves, biofuels and the sellers' margins, which no public
source splits per litre for each day.
"""
import json
from datetime import date, timedelta
from pathlib import Path
from typing import Optional

TAXES = Path(__file__).with_name("taxes.json")
# Fuels whose tax is the one for unleaded petrol or road diesel.
KIND = {2101: "gasoleo", 2105: "gasoleo", 3201: "gasolina", 3205: "gasolina",
        3400: "gasolina", 3405: "gasolina"}
# ISP changes most weeks. After this long without a new rate, the screen says it may be out of date.
RATES_OLD_AFTER = timedelta(days=7)
LITRES_PER_BARREL = 158.987


def load(path=TAXES):
    return json.loads(Path(path).read_text("utf-8"))


def merge(taxes, rows=(), eurusd=None):
    """The hand-kept file, plus the rates the hourly job read from the Diário da República.

    For the same start date, the rates read from the portaria win.
    """
    periods = {p["from"]: p for p in taxes["isp"]}
    for r in rows:
        periods[r["starts"]] = {
            "from": r["starts"], "name": r["name"], "url": r["url"], "official": True,
            **{key: {k: r[f"{field}_{k}" if field else k] for k in ("gasolina", "gasoleo")}
               for key, field in (("rate", None), ("road", "road"), ("discount", "discount"),
                                  ("relief_per_litre", "relief"))}}
    merged = dict(taxes, isp=sorted(periods.values(), key=lambda p: p["from"]))
    if eurusd and eurusd["date"] > taxes["eurusd"]["date"]:
        merged["eurusd"] = dict(taxes["eurusd"], **eurusd)
    return merged


def carbon_rate(taxes, year):
    """This year's carbon rate, or the latest one marked as old."""
    years = sorted(int(y) for y in taxes["co2_rate"] if int(y) <= year)
    if not years:
        return None
    return dict(taxes["co2_rate"][str(years[-1])], old=years[-1] != year)


def in_force(taxes, today):
    """The ISP period in force on `today`, or None before the first one."""
    periods = sorted((p for p in taxes["isp"] if date.fromisoformat(p["from"]) <= today),
                     key=lambda p: p["from"])
    return periods[-1] if periods else None


def split(price, kind, period, co2_rate, co2_factor, vat):
    """Split one price per litre (VAT included) into its parts, in euros per litre."""
    vat_part = price * vat / (1 + vat)
    isp = period["rate"][kind] / 1000
    co2 = co2_rate["eur_per_tonne"] * co2_factor / 1000
    rest = price - vat_part - isp - co2
    return dict(price=price, product=rest, isp=isp, co2=co2, vat=vat_part,
                road=period["road"][kind] / 1000, vat_on_taxes=(isp + co2) * vat)


def breakdown(summary, fuel, today, taxes=None) -> Optional[dict]:
    """The breakdown for one fuel, from the national summary of current prices."""
    taxes = taxes or load()
    kind = KIND.get(fuel)
    period = in_force(taxes, today)
    co2_rate = carbon_rate(taxes, today.year)
    if kind is None or period is None or co2_rate is None or summary["average"] is None:
        return None
    vat = taxes["vat"]

    def parts(price):
        found = split(price, kind, period, co2_rate, taxes["co2_factor"][kind], vat)
        return {k: round(v, 4) for k, v in found.items()}
    ends = {}
    for end in ("cheapest", "most_expensive"):
        station = summary[end]
        ends[end] = station and dict(name=station["name"], brand=station["brand"],
                                     municipality=station["municipality"], **parts(station["price"]))
    return dict(
        fuel=fuel, kind=kind, n_stations=summary["n_stations"],
        average=parts(summary["average"]), **ends,
        vat_rate=vat,
        isp=dict(since=period["from"], official=period["official"], name=period["name"], url=period["url"],
                 discount=period["discount"][kind] / 1000, relief=period["relief_per_litre"][kind] or 0,
                 old=today - date.fromisoformat(period["from"]) > RATES_OLD_AFTER),
        co2=dict(eur_per_tonne=co2_rate["eur_per_tonne"], factor=taxes["co2_factor"][kind],
                 name=co2_rate["name"], url=co2_rate["url"], old=co2_rate["old"]),
        eurusd=taxes["eurusd"], litres_per_barrel=LITRES_PER_BARREL,
        sources=dict(vat=taxes["vat_source"], co2_factor=taxes["co2_factor_source"]),
    )
