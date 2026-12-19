import sqlite3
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
    # No carbon rate for 2028 yet: the last one, marked as old.
    later = costs.breakdown(summary, 2101, date(2028, 1, 3), taxes)["co2"]
    assert (later["eur_per_tonne"], later["old"]) == (78.2859, True)
    assert costs.breakdown(summary, 2101, date(2026, 12, 15), taxes)["co2"]["old"] is False
    assert costs.breakdown(summary, 2101, date(2025, 12, 31), taxes) is None   # nothing that early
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


ROW = dict(starts="2026-12-15", name="Portaria n.º 1-A/2026/1, de 12 de dezembro", url="https://dr/1-a",
           gasolina=480.0, gasoleo=300.0, road_gasolina=87.0, road_gasoleo=111.0,
           discount_gasolina=17.52, discount_gasoleo=61.6, relief_gasolina=0.16, relief_gasoleo=0.19,
           found_at="2026-12-12T20:00:00Z")


def test_rates_read_from_the_portarias_come_first():
    taxes = costs.load()
    merged = costs.merge(taxes, [ROW, dict(ROW, starts="2026-12-14", gasoleo=305.0)],
                         dict(date="2026-12-31", rate=1.1))
    starts = [p["from"] for p in merged["isp"]]
    assert starts == sorted(set(starts)) and "2026-12-15" in starts
    replaced = costs.in_force(merged, date(2026, 12, 14))
    assert replaced["rate"]["gasoleo"] == 305.0 and replaced["official"]   # same day as the file: the portaria wins
    assert costs.in_force(merged, date(2026, 12, 15))["relief_per_litre"] == dict(gasolina=0.16, gasoleo=0.19)
    assert merged["eurusd"]["rate"] == 1.1 and merged["eurusd"]["url"] == taxes["eurusd"]["url"]
    assert costs.merge(taxes, [], dict(date="2020-01-01", rate=2.0))["eurusd"]["rate"] == taxes["eurusd"]["rate"]


def test_the_screen_uses_the_rates_in_the_price_database(make_client, tmp_path):
    client = make_client(DIESEL)
    conn = sqlite3.connect(tmp_path / "test.db")
    conn.execute("INSERT INTO isp_rates VALUES (:starts, :name, :url, :gasolina, :gasoleo, :road_gasolina, "
                 ":road_gasoleo, :discount_gasolina, :discount_gasoleo, :relief_gasolina, :relief_gasoleo, "
                 ":found_at)", ROW)
    conn.execute("INSERT INTO exchange_rates VALUES ('2026-12-30', 1.2)")
    conn.commit()
    conn.close()
    r = client.get("/api/price-breakdown", params=dict(fuel=2101)).json()
    assert r["average"]["isp"] == 0.3 and r["isp"]["name"].startswith("Portaria n.º 1-A")
    assert (r["isp"]["since"], r["isp"]["relief"], r["eurusd"]["rate"]) == ("2026-12-15", 0.19, 1.2)


def test_no_discount_means_no_relief():
    taxes = costs.merge(costs.load(), [dict(ROW, relief_gasolina=None, relief_gasoleo=None)])
    summary = dict(average=1.9, n_stations=1, cheapest=None, most_expensive=None)
    assert costs.breakdown(summary, 2101, date(2026, 12, 15), taxes)["isp"]["relief"] == 0
