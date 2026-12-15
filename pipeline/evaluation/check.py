"""Check the hand-made labels: every figure must really appear in its article.

    python evaluation/check.py      (from pipeline/; downloads the articles once)

Catches typing mistakes in articles.json, and articles that changed or disappeared.
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from articles import ArticleError, Reader  # noqa: E402
from extract import appears  # noqa: E402

CACHE = HERE.parent.parent / ".articles"


def problems(item, article):
    text = f"{item['title']}\n{article['text']}"
    for estimate in item.get("estimates", []):
        for change in estimate["changes"]:
            for key in ("cents_low", "cents_high"):
                if change[key] is not None and not appears(change[key], text):
                    yield f"{change['fuel']} {change[key]} is not in the text"
        for price in estimate["expected_prices"]:
            for key in ("euros_low", "euros_high"):
                if not appears(price[key], text, True):
                    yield f"{price['fuel']} {price[key]} € is not in the text"


def main():
    items = json.loads((HERE / "articles.json").read_text("utf-8"))
    reader, bad = Reader(CACHE), 0
    for item in items:
        try:
            found = list(problems(item, reader.read(item["url"])))
        except ArticleError as error:
            found = [str(error)]
        for problem in found:
            bad += 1
            print(f"{item['publisher']} {item['published']}: {problem}\n  {item['url']}")
    print(f"{len(items)} articles, {bad} problems")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
