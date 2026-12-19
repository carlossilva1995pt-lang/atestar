import sys
from datetime import date
from pathlib import Path

import pytest

import common
import taxes

FIXTURES = Path(__file__).parent / "fixtures"
TEXT = {name: (FIXTURES / f"{name}.txt").read_text("utf-8") for name in
        ("portaria-579-A-2026", "portaria-562-A-2026", "portaria-451-A-2026-at")}
PDF = "https://files.diariodarepublica.pt/1s/2026/12/24402/0000200003.pdf"
TITLE = "Portaria n.º 579-A/2026/1  -  Diário da República n.º 244/2026, Suplemento, Série I de 2026-12-18"


def feed(*items):
    body = "".join(f"<item><title>{t}</title><description type=\"html\"><![CDATA[{d}]]></description>"
                   f"<link><![CDATA[{link}]]></link></item>" for t, d, link in items)
    return f"<?xml version=\"1.0\" encoding=\"UTF-8\" ?><rss version=\"2.0\"><channel>{body}</channel></rss>".encode()


SERIE1 = feed(
    ("Portaria n.º 579/2026/1  -  Diário da República n.º 244/2026, Série I de 2026-12-18",
     "Ambiente e Energia Aprova a delimitação do perímetro de proteção da captação.", "https://x/1.pdf"),
    (TITLE, "Finanças e Ambiente e Energia Procede à revisão e fixação das taxas unitárias do imposto "
            "sobre os produtos petrolíferos e energéticos.", PDF),
    (TITLE, "Finanças e Ambiente e Energia Procede à revisão e fixação das taxas unitárias do imposto "
            "sobre os produtos petrolíferos e energéticos.", "https://x/img.jpg"))
PAGES = feed((TITLE, "…", "https://diariodarepublica.pt/dr/detalhe/portaria/579-a-2026-1206654092"))
NOW = common.from_iso("2026-12-19T15:00:00Z")  # a Saturday


class FakeGitHub:
    def __init__(self):
        self.issues = []

    def create(self, title, text):
        self.issues.append((title, text))
        return len(self.issues)


def getter(pdf_text=TEXT["portaria-579-A-2026"]):
    calls = []

    def get(url):
        calls.append(url)
        return {taxes.FEED: SERIE1, taxes.PAGES: PAGES}.get(url, b"%PDF")
    return get, calls, (lambda data: pdf_text)


def test_reads_this_weeks_portaria():
    assert taxes.read(TEXT["portaria-579-A-2026"]) == dict(
        name="Portaria n.º 579-A/2026/1, de 18 de dezembro", starts="2026-12-21",
        gasolina=474.57, gasoleo=309.92, road_gasolina=87.0, road_gasoleo=111.0,
        discount_gasolina=22.95, discount_gasoleo=51.68, relief_gasolina=0.171, relief_gasoleo=0.177)


def test_reads_older_wording():
    """October: the tax authority's copy, no comma before 'no valor', no «Redução do ISP+IVA»."""
    r = taxes.read(TEXT["portaria-451-A-2026-at"])
    assert (r["name"], r["starts"], r["gasolina"], r["gasoleo"]) == (
        "Portaria n.º 451-A/2026/1, de 9 de outubro", "2026-10-12", 419.48, 265.13)
    assert (r["discount_gasoleo"], r["discount_gasolina"]) == (96.47, 78.04)
    assert r["relief_gasolina"] is r["relief_gasoleo"] is None


def test_the_discount_is_read_in_either_order():
    text = taxes.tidy(TEXT["portaria-579-A-2026"]).replace(
        "ao gasóleo rodoviário e à gasolina sem chumbo são de 51,68 € e de 22,95 €",
        "à gasolina sem chumbo e ao gasóleo rodoviário são de 22,95 € e de 51,68 €")
    r = taxes.read(text)
    assert (r["discount_gasolina"], r["discount_gasoleo"]) == (22.95, 51.68)


@pytest.mark.parametrize("change", [
    ("é fixada no valor de 309,92", "é fixada em 309,92"),        # diesel rate missing
    ("são de 51,68 € e de 22,95 €", "são os do anexo"),             # discount mentioned, no amounts
    ("entra em vigor no dia 21 de dezembro", "entra em vigor amanhã"),
    ("b) Gasóleo rodoviário: 0,177", "b) Gasóleo: 0,177"),          # only one «Redução»
])
def test_anything_unclear_is_refused(change):
    with pytest.raises(taxes.Unreadable):
        text = taxes.tidy(TEXT["portaria-579-A-2026"])
        assert change[0] in text
        taxes.read(text.replace(*change))


def test_checks():
    new, old = taxes.read(TEXT["portaria-579-A-2026"]), dict(taxes.read(TEXT["portaria-562-A-2026"]))
    assert taxes.check(new, old, date(2026, 12, 18)) == ([], [])
    # Rate plus discount stayed at 497,52 and 361,60: a change there is worth a look.
    assert taxes.check(dict(new, gasolina=480.0), old, date(2026, 12, 18))[1]
    assert taxes.check(dict(new, gasoleo=420.0), old, date(2026, 12, 18))[0]       # 11 cents in a week
    assert taxes.check(dict(new, gasolina=2.0), old, date(2026, 12, 18))[0]        # out of range
    assert taxes.check(dict(new, starts="2026-12-07"), old, None)[0]              # not after the last one
    assert taxes.check(new, old, date(2026, 9, 1))[0]                              # far from publication


def test_a_new_portaria_is_stored_once(tmp_path):
    conn = common.connect(tmp_path / "a.db")
    get, calls, pdf = getter()
    github = FakeGitHub()
    said = taxes.step_isp(conn, NOW, get=get, github=github, read_pdf=pdf)
    assert "579-A/2026/1" in said and "petrol 474.57" in said
    row = dict(conn.execute("SELECT * FROM isp_rates").fetchone())
    assert row["name"] == "Portaria n.º 579-A/2026/1, de 18 de dezembro"
    assert row["url"].endswith("579-a-2026-1206654092") and row["starts"] == "2026-12-21"
    assert calls == [taxes.FEED, taxes.PAGES, PDF] and github.issues == []
    # Next hour: still in the feed, already stored, so only the feed is read.
    calls.clear()
    assert taxes.step_isp(conn, NOW, get=get, github=github, read_pdf=pdf) == "no new ISP portaria"
    assert calls == [taxes.FEED]


def test_an_unreadable_portaria_goes_to_carlos_once(tmp_path):
    conn = common.connect(tmp_path / "a.db")
    get, calls, pdf = getter(pdf_text="Texto ilegível")
    github = FakeGitHub()
    assert "not used" in taxes.step_isp(conn, NOW, get=get, github=github, read_pdf=pdf)
    assert conn.execute("SELECT COUNT(*) FROM isp_rates").fetchone()[0] == 0
    assert len(github.issues) == 1 and "579-A/2026/1" in github.issues[0][0]
    taxes.step_isp(conn, NOW, get=get, github=github, read_pdf=pdf)
    assert len(github.issues) == 1


def test_the_text_must_be_the_portaria_in_the_feed(tmp_path):
    conn = common.connect(tmp_path / "a.db")
    get, _, pdf = getter(pdf_text=TEXT["portaria-562-A-2026"])
    github = FakeGitHub()
    assert "not used" in taxes.step_isp(conn, NOW, get=get, github=github, read_pdf=pdf)
    assert "562-A" in github.issues[0][1]


def test_a_surprising_but_valid_rate_is_used_and_flagged(tmp_path):
    conn = common.connect(tmp_path / "a.db")
    taxes.save(conn, dict(taxes.read(TEXT["portaria-562-A-2026"])), "https://x", NOW)
    text = taxes.tidy(TEXT["portaria-579-A-2026"]).replace("474,57", "478,57")
    get, _, pdf = getter(pdf_text=text)
    github = FakeGitHub()
    taxes.step_isp(conn, NOW, get=get, github=github, read_pdf=pdf)
    assert taxes.latest(conn)["gasolina"] == 478.57
    assert len(github.issues) == 1 and "worth a look" in github.issues[0][0]


def test_without_the_pdf_reader_it_asks_for_it(monkeypatch):
    monkeypatch.setitem(sys.modules, "pypdf", None)
    with pytest.raises(SystemExit) as exit:
        taxes.pdf_text(b"%PDF")
    assert exit.value.code == taxes.NEEDS_READER


ECB_XML = b"""<?xml version="1.0" encoding="UTF-8"?><gesmes:Envelope xmlns:gesmes="http://www.gesmes.org/xml/2002-08-01"
xmlns="http://www.ecb.int/vocabulary/2002-08-01/eurofxref"><Cube><Cube time='2026-12-18'>
<Cube currency='USD' rate='1.0704'/><Cube currency='JPY' rate='160.1'/></Cube></Cube></gesmes:Envelope>"""


def test_the_exchange_rate_is_read_once_a_working_day(tmp_path):
    conn = common.connect(tmp_path / "a.db")
    calls = []
    get = lambda url: calls.append(url) or ECB_XML  # noqa: E731
    assert taxes.step_exchange(conn, NOW, get=get) == "1 € = 1.0704 US$ on 2026-12-18"
    assert taxes.step_exchange(conn, NOW, get=get) == "exchange rate up to date"   # Saturday
    assert taxes.step_exchange(conn, common.from_iso("2026-12-21T10:00:00Z"), get=get) == "exchange rate up to date"
    assert len(calls) == 1
    taxes.step_exchange(conn, common.from_iso("2026-12-21T16:30:00Z"), get=get)   # Monday afternoon
    assert len(calls) == 2


def test_expected_rate_day():
    assert taxes.expected_rate_day(common.from_iso("2026-12-21T09:00:00Z")) == date(2026, 12, 18)
    assert taxes.expected_rate_day(common.from_iso("2026-12-22T17:00:00Z")) == date(2026, 12, 22)
