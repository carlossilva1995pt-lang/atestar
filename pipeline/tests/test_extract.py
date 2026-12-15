import io
import json
import urllib.error
from copy import deepcopy
from datetime import datetime, timezone

import pytest

import extract
from evaluation import run
from extract import ModelError, OpenAI, api_key, appears, coming_monday, validate

FRIDAY = datetime(2026, 12, 11, 10, tzinfo=timezone.utc)
TEXT = ("O gasóleo deverá descer 8,5 cêntimos e a gasolina meio cêntimo, segundo o ACP. "
        "O preço médio passa para 1,901 euros por litro.")


def article(text=TEXT, published=FRIDAY):
    return {"title": "Combustíveis", "text": text, "published": published}


def change(fuel="gasoleo_simples", direction="down", low=8.5, high=8.5):
    return {"fuel": fuel, "direction": direction, "cents_low": low, "cents_high": high}


def raw(*changes, **extra):
    estimate = {"source": "ACP", "scope": "average", "includes_tax_change": "no",
                "changes": list(changes or [change()]), "expected_prices": []}
    return {"is_forecast": True, "effective_date": "2026-12-14", "confidence": "high",
            "estimates": [estimate], **extra}


def test_a_good_answer_is_accepted_with_signed_cents():
    got = validate(raw(change(), change("gasolina_95", "down", 0.5, 0.5)), article())
    assert got["status"] == "ok" and got["effective_date"] == "2026-12-14"
    assert [c["cents_low"] for c in got["estimates"][0]["changes"]] == [-8.5, -0.5]


def test_a_range_keeps_both_ends_in_order():
    got = validate(raw(change(low=0.5, high=1)), article("entre meio cêntimo e um cêntimo"))
    made = got["estimates"][0]["changes"][0]
    assert (made["cents_low"], made["cents_high"]) == (-1, -0.5)


def test_a_figure_not_in_the_article_is_dropped():
    got = validate(raw(change(low=7, high=7)), article())
    assert got["status"] == "review" and got["estimates"] == []


def test_over_20_cents_is_kept_for_review():
    got = validate(raw(change(direction="up", low=23.4, high=23.4)), article("sobe 23,4 cêntimos"))
    assert got["status"] == "review"
    assert got["estimates"][0]["changes"][0]["cents_high"] == 23.4


def test_exactly_20_cents_needs_no_review():
    got = validate(raw(change(direction="up", low=20, high=20)), article("sobe 20 cêntimos"))
    assert got["status"] == "ok"


def test_impossible_change_is_dropped():
    got = validate(raw(change(low=85, high=85)), article("85 cêntimos"))
    assert got["estimates"] == [] and got["status"] == "review"


def test_wrong_date_goes_to_review_with_the_right_one():
    got = validate(raw(effective_date="2026-12-07"), article())
    assert got["status"] == "review" and got["effective_date"] == "2026-12-14"


def test_low_confidence_goes_to_review():
    assert validate(raw(confidence="low"), article())["status"] == "review"


def test_direction_without_a_figure():
    got = validate(raw(change(low=None, high=None)), article())
    assert got["estimates"][0]["changes"][0]["cents_low"] is None


def test_expected_price_must_be_in_the_article():
    answer = raw()
    price = {"fuel": "gasoleo_simples", "euros_low": 1.901, "euros_high": 1.901}
    answer["estimates"][0]["expected_prices"] = [price, {**price, "euros_low": 1.8, "euros_high": 1.8}]
    assert validate(answer, article())["estimates"][0]["expected_prices"] == [price]


def test_not_a_forecast_is_ignored():
    assert validate(raw(is_forecast=False), article())["status"] == "ignored"


@pytest.mark.parametrize("day, monday", [(10, 14), (13, 14), (14, 14), (15, 21)])
def test_coming_monday(day, monday):
    assert coming_monday(datetime(2026, 12, day, 12, tzinfo=timezone.utc)).day == monday


def test_coming_monday_uses_lisbon_time():
    late_sunday = datetime(2026, 7, 5, 23, 30, tzinfo=timezone.utc)  # Monday 00:30 in Lisbon
    assert coming_monday(late_sunday).isoformat() == "2026-07-06"


def test_appears():
    assert appears(0.5, "sobe meio cêntimo") and appears(1.95, "0,0195 euros")
    assert appears(8.5, "desce 8.5 cêntimos") and appears(2.1, "2,10 euros", True)
    assert not appears(8.5, "desce 18,5 cêntimos") and not appears(8, "desce 8,5 cêntimos")


# --- talking to OpenAI ----------------------------------------------------

def reply(text="{}", **extra):
    return {"status": "completed", "usage": {"input_tokens": 1000, "output_tokens": 200},
            "output": [{"type": "reasoning"}, {"type": "message", "content": [
                {"type": "output_text", "text": text}]}], **extra}


def failure(status, code, headers=None):
    body = json.dumps({"error": {"type": "x", "code": code, "message": "key sk-secret"}})
    return urllib.error.HTTPError("u", status, "x", headers or {}, io.BytesIO(body.encode()))


def model(*answers):
    queue, waits, bodies = list(answers), [], []

    def opener(body):
        bodies.append(body)
        item = queue.pop(0)
        if isinstance(item, Exception):
            raise item
        return item
    made = OpenAI("gpt-6-luna", key="k", opener=opener, sleep=waits.append)
    made.waits, made.bodies = waits, bodies
    return made


def test_request_is_strict_and_not_stored():
    m = model(reply('{"a": 1}'))
    assert m.ask("i", "t", extract.SCHEMA) == {"a": 1}
    assert m.bodies[0]["store"] is False and m.bodies[0]["text"]["format"]["strict"] is True
    assert m.cost == pytest.approx(0.0002)


def test_busy_service_is_retried_after_the_time_it_asks():
    m = model(failure(429, "slow_down", {"Retry-After": "7"}), reply())
    assert m.ask("i", "t", {}) == {} and m.waits == [7]


@pytest.mark.parametrize("error", [failure(429, "credit_balance_exhausted"),
                                   failure(429, "project_spend_limit_exceeded"),
                                   failure(401, "invalid_api_key")])
def test_no_credit_or_bad_key_stops_at_once(error):
    m = model(error)
    with pytest.raises(ModelError) as caught:
        m.ask("i", "t", {})
    assert m.waits == [] and "sk-secret" not in str(caught.value)


def test_gives_up_after_a_few_tries():
    m = model(*[OSError("down")] * 4)
    with pytest.raises(ModelError, match="did not answer"):
        m.ask("i", "t", {})


@pytest.mark.parametrize("bad", [
    reply("not json"), reply(status="incomplete"),
    {"status": "completed", "output": [{"type": "message", "content": [
        {"type": "refusal", "refusal": "no"}]}]}])
def test_unusable_answers(bad):
    with pytest.raises(ModelError):
        model(bad).ask("i", "t", {})


def test_schema_follows_the_strict_rules():
    def walk(node):
        if node.get("type") == "object":
            assert node["additionalProperties"] is False
            assert node["required"] == list(node["properties"])
            for child in node["properties"].values():
                walk(child)
        elif node.get("type") == "array":
            walk(node["items"])
    walk(extract.SCHEMA)


def test_key_comes_from_env_file_and_empty_is_an_error(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    env = tmp_path / ".env"
    env.write_text("OPENAI_API_KEY=\n")
    with pytest.raises(ModelError, match="empty"):
        api_key(env=env)
    env.write_text("# x\nOPENAI_API_KEY = abc\n")
    assert api_key(env=env) == "abc"


# --- the accuracy test itself ---------------------------------------------

LABELS = json.loads((run.HERE / "articles.json").read_text("utf-8"))


def perfect(label):
    return {"is_forecast": label["is_forecast"], "effective_date": label.get("effective_date"),
            "estimates": deepcopy(label.get("estimates", []))}


def test_perfect_answers_score_full_marks_in_any_order():
    for label in LABELS:
        result = perfect(label)
        result["estimates"].reverse()
        assert all(ok for _, ok, _ in run.score(label, result)), label["url"]


def fails(label, result):
    return {field for field, ok, _ in run.score(label, result) if not ok}


def test_mistakes_are_counted():
    label = next(a for a in LABELS if a["is_forecast"] and len(a["estimates"]) == 1
                 and len(a["estimates"][0]["changes"]) == 2
                 and a["estimates"][0]["changes"][0]["cents_low"] is not None)
    missed = {**perfect(label), "is_forecast": False, "effective_date": None, "estimates": []}
    assert {"forecast", "date", "direction", "value"} <= fails(label, missed)
    wrong = perfect(label)
    wrong["estimates"][0]["changes"][0]["cents_low"] += 3
    wrong["estimates"][0]["changes"][0]["cents_high"] += 3
    assert {"value", "extra"} <= fails(label, wrong)
    invented = perfect(label)
    invented["estimates"].append(deepcopy(wrong["estimates"][0]))
    assert fails(label, invented) == {"extra"}


def test_both_parts_hold_enough_articles():
    parts = [run.part_of(a["url"]) for a in LABELS if a["is_forecast"]]
    assert parts.count("check") >= 12 and parts.count("tune") >= 25
