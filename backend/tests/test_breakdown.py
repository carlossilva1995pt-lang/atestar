from datetime import date

import pytest

from backend import breakdown as costs
from backend import config
from conftest import row

DIESEL = {
    2101: [row(1, "1,900 €", "BP"), row(2, "1,800 €", lat=38.70)],
    1120: [row(3, "0,900 €")],
}


def test_the_parts_add_up_to_the_price(make_client):
    r = make_client(DIESEL).get("/api/price-breakdown", params=dict(fuel=2101)).json()
    a = r["average"]
    assert a["price"] == pytest.approx(1.85)
    assert a["isp"] == pytest.approx(0.30718, abs=1e-4)          # Portaria 563-B/2026/1, from 14 Dec
    assert a["co2"] == pytest.approx(70.0405 * 2.474862 / 1000, abs=1e-4)
    assert a["vat"] == pytest.approx(1.85 * 0.23 / 1.23, abs=1e-4)
    assert a["product"] + a["isp"] + a["co2"] + a["vat"] == pytest.approx(1.85, abs=2e-4)
    assert a["road"] == pytest.approx(0.111)
    assert (r["cheapest"]["price"], r["most_expensive"]["price"]) == (1.8, 1.9)
    # Two stations pay the same fixed taxes; only the rest and its VAT differ.
    assert r["cheapest"]["isp"] == r["most_expensive"]["isp"]
    assert r["isp"]["since"] == "2026-12-14" and r["isp"]["official"] and not r["isp"]["old"]
    assert r["kind"] == "gasoleo" and r["last_update"] == "2026-12-15T13:40:35Z"


def test_only_petrol_and_diesel(make_client):
    client = make_client(DIESEL)
    r = client.get("/api/price-breakdown", params=dict(fuel=1120))
    assert r.status_code == 404 and r.json()["detail"]["code"] == "no_breakdown"
    assert client.get("/api/price-breakdown", params=dict(fuel=3201)).status_code == 404  # not sold here


def periods():
    taxes = costs.load()
    taxes["isp"] = [dict(taxes["isp"][0], **{"from": "2026-12-14"}), dict(taxes["isp"][0], **{"from": "2026-12-21"})]
    return taxes


def test_the_rate_in_force_follows_the_date():
    taxes = periods()
    assert costs.in_force(taxes, date(2026, 12, 13)) is None
    assert costs.in_force(taxes, date(2026, 12, 20))["from"] == "2026-12-14"
    assert costs.in_force(taxes, date(2026, 12, 21))["from"] == "2026-12-21"


def test_old_rates_and_missing_years_are_flagged():
    taxes = periods()
    summary = dict(average=1.9, n_stations=1, cheapest=None, most_expensive=None)
    assert costs.breakdown(summary, 2101, date(2026, 12, 28), taxes)["isp"]["old"] is False
    assert costs.breakdown(summary, 2101, date(2026, 12, 29), taxes)["isp"]["old"] is True
    assert costs.breakdown(summary, 2101, date(2028, 1, 3), taxes) is None   # no carbon rate for 2028
    assert costs.breakdown(dict(summary, average=None), 2101, date(2026, 12, 15), taxes) is None


def test_the_tax_file_is_complete():
    taxes = costs.load()
    starts = [p["from"] for p in taxes["isp"]]
    assert starts == sorted(set(starts))
    for p in taxes["isp"]:
        for key in ("rate", "road", "discount", "relief_per_litre"):
            assert set(p[key]) == {"gasolina", "gasoleo"}, (p["from"], key)
        assert p["name"] and p["url"].startswith("https://")
        assert p["rate"]["gasolina"] > p["rate"]["gasoleo"] > p["road"]["gasoleo"]
    assert set(taxes["co2_factor"]) == {"gasolina", "gasoleo"}


def test_it_matches_the_published_tax_share():
    """Week of 14 to 20 December 2026: taxes were 53,0 % of petrol and 43,7 % of diesel."""
    taxes = costs.load()
    for fuel, price, share in ((3201, 1.837, 0.530), (2101, 1.923, 0.437)):
        a = costs.breakdown(dict(average=price, n_stations=1, cheapest=None, most_expensive=None),
                            fuel, date(2026, 12, 16), taxes)["average"]
        assert (a["isp"] + a["co2"] + a["vat"]) / price == pytest.approx(share, abs=0.001)


def test_the_screen_is_linked():
    html = (config.ROOT / "frontend" / "index.html").read_text("utf-8")
    assert 'href="#/preco"' in html
    assert "preco:" in (config.ROOT / "frontend" / "js" / "app.js").read_text("utf-8")
