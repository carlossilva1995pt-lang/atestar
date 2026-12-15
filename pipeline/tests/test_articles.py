import json
import urllib.error
from collections import Counter
from datetime import date
from pathlib import Path

import pytest

from articles import ArticleError, Reader, ascii_url, parse
from evaluation.check import problems
from extract import appears

LABELS = json.loads((Path(__file__).parent.parent / "evaluation" / "articles.json")
                    .read_text("utf-8"))
BODY = "O gasóleo deverá descer oito cêntimos na próxima semana, segundo o ACP. " * 10
PAGE = f"""<html><head><meta property="og:title" content="Gas&oacute;leo desce">
<meta property="article:published_time" content="2026-12-11T10:21:40+00:00"></head><body>
<nav><p>Menu com muitas palavras que não interessam a ninguém</p></nav>
<article><h3>Outra</h3><p>Gasolina sobe 99 cêntimos, diz uma notícia antiga qualquer.</p></article>
<div><p>{BODY}</p></div></body></html>"""


def site(pages, seen=None):
    def open_url(url):
        if seen is not None:
            seen.append(url)
        page = pages.get(url)
        if page is None:
            raise urllib.error.HTTPError(url, 404, "missing", {}, None)
        return page
    return open_url


def reader(pages, **kwargs):
    return Reader(pause=0, opener=site(pages, kwargs.pop("seen", None)), **kwargs)


def test_keeps_the_article_and_drops_cards_for_other_stories():
    article = parse(PAGE)
    assert article["title"] == "Gasóleo desce"
    assert article["published"].date() == date(2026, 12, 11)
    assert "oito cêntimos" in article["text"]
    assert "99" not in article["text"] and "Menu" not in article["text"]


def test_advert_code_is_removed():
    page = PAGE.replace("segundo o ACP. ", 'segundo o ACP. ads.slot({"sizes":[[1,1]]}); ', 1)
    assert "sizes" not in parse(page)["text"]


def test_missing_date_is_none():
    assert parse(PAGE.replace("article:published_time", "x"))["published"] is None


@pytest.mark.parametrize("rules", [
    "User-agent: *\nDisallow: /",
    "User-agent: *\nAllow: /\n\nUser-agent: GPTBot\nDisallow: /",
    "User-agent: OpenAI\nDisallow: /",
])
def test_robots_that_block_us_or_the_ai_service_are_respected(rules):
    seen = []
    r = reader({"https://a.pt/robots.txt": rules, "https://a.pt/x": PAGE}, seen=seen)
    with pytest.raises(ArticleError, match="robots"):
        r.read("https://a.pt/x")
    assert seen == ["https://a.pt/robots.txt"]


def test_unreachable_robots_means_stay_out():
    def broken(url):
        raise OSError("down")
    with pytest.raises(ArticleError, match="robots"):
        Reader(pause=0, opener=broken).read("https://a.pt/x")


def test_subscriber_articles_are_refused():
    locked = PAGE.replace("</head>", '<script type="application/ld+json">'
                          '{"isAccessibleForFree": false}</script></head>')
    with pytest.raises(ArticleError, match="subscribers"):
        reader({"https://a.pt/x": locked}).read("https://a.pt/x")


def test_second_read_comes_from_the_local_copy(tmp_path):
    seen = []
    r = reader({"https://a.pt/x": PAGE}, seen=seen, cache=tmp_path)
    assert r.read("https://a.pt/x")["text"] == r.read("https://a.pt/x")["text"]
    assert seen.count("https://a.pt/x") == 1


def test_emoji_addresses():
    assert ascii_url("https://a.pt/⛽-x/%e2%9b%bd") == "https://a.pt/%E2%9B%BD-x/%e2%9b%bd"


# --- the labels -----------------------------------------------------------

def test_label_set_is_large_and_varied():
    forecasts = [a for a in LABELS if a["is_forecast"]]
    assert len(forecasts) >= 30 and len(LABELS) - len(forecasts) >= 10
    assert len({a["publisher"] for a in forecasts}) >= 6
    assert len({a["published"][:7] for a in forecasts}) >= 6
    assert max(Counter(a["url"] for a in LABELS).values()) == 1


def test_labels_are_well_formed():
    for a in LABELS:
        if not a["is_forecast"]:
            assert "estimates" not in a
            continue
        effective = date.fromisoformat(a["effective_date"])
        assert effective.weekday() == 0
        assert 0 <= (effective - date.fromisoformat(a["published"])).days < 7
        assert a["estimates"]
        for e in a["estimates"]:
            assert e["scope"] in ("average", "low_cost")
            assert e["includes_tax_change"] in ("yes", "no", "unknown")
            for c in e["changes"]:
                assert c["fuel"] in ("gasoleo_simples", "gasolina_95")
                low, high = c["cents_low"], c["cents_high"]
                assert (low is None) == (high is None)
                if low is not None:
                    assert low <= high and (low > 0) == (c["direction"] == "up")


def test_check_notices_a_wrong_figure():
    item = {"title": "", "estimates": [{"expected_prices": [], "changes": [
        {"fuel": "gasoleo_simples", "direction": "down", "cents_low": -8.5, "cents_high": -8.5}]}]}
    assert list(problems(item, {"text": "desce 8,5 cêntimos"})) == []
    assert list(problems(item, {"text": "desce 18,5 cêntimos"}))
    assert appears(0.5, "sobe meio cêntimo") and not appears(1.5, "sobe 11,5 cêntimos")
