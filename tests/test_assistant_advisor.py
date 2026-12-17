"""Behavior checks against real local calculations. Provider prose and search are test doubles."""
import json
import sqlite3
from contextlib import closing
import os
from copy import deepcopy
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import Mock

import pytest
from streamlit.testing.v1 import AppTest

from src.education import conversation, openai_intent as ai
from src.education.assistant_scenarios import Scenario, prepare_turn
from src.education.assistant_tools import collect
from src.education.prediction import evaluate_shipment, option_key, recommendation, service_name
from src.us_simulation.lab import load_public_simulation

APP = Path(__file__).resolve().parents[1] / "app.py"
ASK = "app_pages/recommendations.py"
QUESTIONS = (
    "What happens if I need delivery two days earlier?",
    "Which carrier should I choose and why?",
    "Would FedEx be a better option?",
    "How can I reduce my shipping costs?",
    "What would you recommend if money were not a concern?",
    "What if severe weather affects my route?",
    "Why did Ridge Regression outperform Random Forest?",
    "Explain our actual model evaluation metrics.",
    "How could we improve the model using real-world data?",
    "Explain prediction intervals using a simple example.",
    "Research current carrier dimensional weight policies.",
    "Based on everything we discussed, what would you recommend?",
)
SHIP = date.today() + timedelta(days=8)
DUE = SHIP + timedelta(days=7)
SAVED = dict(origin_zip="90210", destination_zip="80202", weight=8.0, length=14.0, width=10.0, height=8.0,
             shipping_date=SHIP, deliver_by=DUE, mode="Business", priority="Balanced")


def response(text):
    return {"status": "completed", "output": [{"type": "message", "role": "assistant",
            "content": [{"type": "output_text", "text": text}]}]}


def provider(key, payload):
    assert key == "test-only" and payload["store"] is False
    if "tools" in payload:
        assert "dimensional" in payload["input"] and "private" not in payload["input"]
        text = "Check the parcel size rules before comparing carrier totals. [source]"
        result = response(text)
        result["output"][0]["content"][0]["annotations"] = [
            dict(type="url_citation", url="https://www.usps.com/business/prices.htm",
                 start_index=text.index("["), end_index=len(text))]
        result["output"].insert(0, dict(type="web_search_call", status="completed", action={"type": "search"}))
        return result
    data = json.loads(payload["input"])
    facts = data["facts"]
    question = data["question"]
    assert not any(value in payload["input"] for value in ("90210", "80202", "test-only"))
    if "follow_up" in data["references"]:
        return response(facts["guidance"] + " {{follow_up}}")
    if "services" in facts:
        choice = facts["winner"] or facts["services"][0]["service"]
        idx = next(i for i, row in enumerate(facts["services"]) if row["service"] == choice)
        if question == QUESTIONS[2]:
            assert data["recent"]
            return response("{{decision}}\n\nCompare the FedEx alternatives before switching.\n{{service4}}\n{{service5}}")
        prefix = "{{change}} " if "before" in facts else ""
        return response(prefix + "{{decision}}\n\n{{service" + str(idx) + "}}\n\n"
                        "Confirm the cutoff and total charges before paying extra.")
    if "example" in facts:
        return response("Think of a window around your best guess. {{example}}")
    if "future_work" in facts:
        return response("Obtain permission for real observations and reserve later dates for independent validation.")
    return response("{{metric0}}\n\nSmaller typical errors can favor a simpler model. Check the separate holdout.")


@pytest.fixture
def mocked(monkeypatch, tmp_path, explanatory_transport):
    for key, value in {"ENABLED": "true", "CONVERSATION": "true", "WEB_SEARCH": "true",
                       "BUDGET_DB": str(tmp_path / "test.sqlite")}.items():
        monkeypatch.setenv("ROUTEWISE_AI_" + key, value)
    monkeypatch.setenv("OPENAI_API_KEY", "test-only")
    post = Mock(side_effect=provider)
    explanatory_transport(post)
    return post


def open_chat(shipment=None):
    app = AppTest.from_file(APP, default_timeout=30).run()
    if shipment:
        app.session_state["shipment"] = deepcopy(shipment)
    return app.switch_page(ASK).run()


def ask(app, q):
    app.chat_input[0].set_value(q).run()
    assert not app.exception, app.exception
    turn = app.session_state["guidance_turns"][-1]
    assert "Analyze your shipment in Shipment Planner" not in turn["local"]
    return turn


@pytest.mark.parametrize("saved", [None, SAVED])
def test_twelve_turns_with_and_without_analyzed_parcel(mocked, saved):
    app = open_chat(saved)
    if saved:
        options = evaluate_shipment(load_public_simulation()[0], saved, "CA", "CO")
        revised = saved | {"deliver_by": DUE - timedelta(days=2)}
        expected, reason = recommendation(options, [], revised, None)
    for index, question in enumerate(QUESTIONS):
        # The application enforces ten attempts per minute. Advance the ledger clock without a real wait.
        if index in (5, 10):
            with closing(sqlite3.connect(os.environ["ROUTEWISE_AI_BUDGET_DB"])) as db, db:
                db.execute("UPDATE education_ai_attempt SET at=at-65")
        turn = ask(app, question)
        assert turn["ai"] and "OpenAI" in turn["label"], (question, turn)
        assert "{{" not in turn["ai"]
        current = mocked.call_args.args[1]
        if index == 10:
            assert "Public research" in turn["label"] and "](https://www.usps.com/" in turn["ai"]
            assert "90210" not in str(current) and str(DUE) not in str(current)
            continue
        facts = json.loads(current["input"])["facts"]
        if index in (0, 1, 2, 3, 4, 5, 11):
            if not saved:
                expected_advice = {0: "buffer", 1: "window", 2: "FedEx", 3: "surcharges", 4: "cutoff",
                                   5: "stress test", 11: "cutoff"}
                assert "origin ZIP" in turn["ai"] and expected_advice[index] in turn["ai"]
                assert not turn["local"]  # Avoid repeating the same follow-up under the assistant answer.
                assert "winner" not in facts
                continue
            assert facts["requested"] == str(revised["deliver_by"])
            if index == 0:
                assert facts["reason"] == reason
                assert facts["winner"] == (service_name(*option_key(expected)) if expected else None)
                assert str(DUE) in turn["ai"] and facts["requested"] in turn["ai"]
                assert "modeled days" in turn["ai"] and "educational estimate" in turn["ai"]
            if index == 2:
                assert "FedEx Ground" in turn["ai"]
            if index == 3:
                assert facts["priority"] == "Cheapest"
            if index >= 4:
                assert facts["priority"] == "Fastest"
            if index in (5, 11):
                assert facts["comparison_weather"] == "Severe regional disruption"
                assert facts["services"][0]["modeled_days"] == round(
                    options[0]["scenarios"]["Severe regional disruption"]["days"], 2)
        elif index == 6:
            assert "0.889" in turn["ai"] and "0.938" in turn["ai"]
        elif index == 7:
            assert "0.921" in turn["ai"] and "Brier" in turn["local"]
        elif index == 8:
            assert "permission" in turn["ai"] and "validation" in turn["ai"]
        elif index == 9:
            assert "Illustration only" in turn["ai"] and "2–4 day" in turn["ai"]
    if saved:
        assert app.session_state["shipment"] == saved
    else:
        assert "shipment" not in app.session_state
    assert "education_result" not in app.session_state
    assert mocked.call_count == len(QUESTIONS)


def test_offline_fill_missing_fields_in_chat_and_clear(monkeypatch):
    monkeypatch.setenv("ROUTEWISE_AI_ENABLED", "false")
    app = open_chat()
    first = ask(app, QUESTIONS[0])
    assert "buffer" in first["local"] and "ground" in first["local"] and "original delivery deadline" in first["local"]
    second = ask(app, "My original deadline is " + str(DUE))
    assert "origin ZIP" in second["local"] and "original delivery deadline" not in second["local"]
    last = ask(app, f"90210 to 80202, 8 lb, 14×10×8 in, shipping {SHIP}, Balanced")
    assert str(DUE) in last["local"] and str(DUE - timedelta(days=2)) in last["local"]
    assert "modeled days" in last["local"] and "unchanged" in last["local"]
    assert "shipment" not in app.session_state and "education_result" not in app.session_state
    assert "FedEx Ground" in ask(app, QUESTIONS[2])["local"]
    next(b for b in app.button if b.label == "Clear conversation").click().run()
    assert app.session_state["guidance_scenario"] == Scenario()
    assert "origin ZIP" in ask(app, QUESTIONS[1])["local"]


def test_saved_parcel_only_asks_for_missing_deadline(mocked):
    app = open_chat(SAVED | {"deliver_by": None})
    first = ask(app, QUESTIONS[0])
    assert "original delivery deadline" in first["ai"] and "weight" not in first["ai"]
    second = ask(app, str(DUE))
    assert str(DUE - timedelta(days=2)) in second["ai"]
    assert app.session_state["shipment"]["deliver_by"] is None
    assert mocked.call_count == 2


def test_rejected_and_timed_out_responses_keep_actionable_calculation(mocked):
    app = open_chat(SAVED)
    mocked.side_effect = [response("UPS Ground is guaranteed to arrive for $1.50."), TimeoutError()]
    rejected = ask(app, QUESTIONS[0])
    assert not rejected["ai"] and "Local fallback" in rejected["label"]
    assert str(DUE - timedelta(days=2)) in rejected["local"] and "$1.50" not in rejected["local"]
    assert "Local fallback" in ask(app, QUESTIONS[1])["label"]
    assert mocked.call_count == 1
    app.session_state["guidance_retry"] = 0
    assert "Local fallback" in ask(app, QUESTIONS[2])["label"]
    assert mocked.call_count == 2


@pytest.mark.parametrize("bad", ["UPS Ground is the recommended option.", "USPS is the cheapest.",
                                 "It will arrive tomorrow.", "Tracking confirms delivery.",
                                 "Try {{service8}}.", "Ridge MAE was 0.01 days.", "It costs $5.00."])
def test_reject_claims_without_support(bad):
    with pytest.raises(ValueError):
        conversation.grounded(bad, {"facts": {}, "references": {}})


def test_supported_pick_and_typed_figures():
    facts = {"winner": "UPS Ground", "priority": "Balanced", "reason": "Balances time and risk."}
    refs = {"service0": "UPS Ground · 3.40 modeled days · entered quote $17.85"}
    data = {"facts": facts, "references": refs}
    text = "UPS Ground is the recommended option for this shipment. {{service0}}"
    assert "$17.85" in conversation.grounded(text, data)
    with pytest.raises(ValueError):
        conversation.grounded("I recommend {{service1}}", dict(facts=facts, references={"service1": "FedEx Ground"}))
    with pytest.raises(ValueError):
        conversation.grounded("FedEx Ground is the recommended option. {{service0}}", data)
    with pytest.raises(ValueError):
        conversation.grounded("FedEx Ground costs $17.85.", data)


def test_coverage_and_calendar_fail_closed():
    bad = collect("recommendation", QUESTIONS[1], shipment=SAVED, confirmations={"90210": "CO"})
    assert "conflicts" in bad.local_text and not bad.facts.get("winner")
    bad = collect("recommendation", QUESTIONS[1], shipment=SAVED, loader=Mock(side_effect=ValueError("private")))
    assert "coverage" in bad.local_text and "private" not in bad.local_text
    missing = collect("customer_deadline", QUESTIONS[0], shipment=SAVED | {"deliver_by": SHIP})
    assert "on or after" in missing.local_text
    for q in ("money is a concern", "the cost matters"):
        assert not prepare_turn(q, "recommendation", Scenario(), SAVED)[0].priority


def test_natural_service_claims_cannot_mix_sources():
    row = dict(service="UPS Ground", educational="$14.00–$18.00", eligible_entered_usd=15.47,
               modeled_days=3.25, arrival=["2027-01-15", "2027-01-17"])
    data = dict(facts={"services": [row]}, references={})
    for text in ("UPS Ground takes 3.25 modeled days.", "UPS Ground entered quote is $15.47.",
                 "UPS Ground educational estimate is $14.00–$18.00.",
                 "UPS Ground modeled window is 2027-01-15 to 2027-01-17."):
        assert conversation.grounded(text, data) == text
    for fabricated in ("FedEx Ground entered quote is $15.47.", "UPS Ground educational estimate is $15.47.",
                       "UPS Ground entered quote is $15.471.", "UPS Ground takes 15.47 modeled days."):
        with pytest.raises(ValueError):
            conversation.grounded(fabricated, data)


@pytest.mark.parametrize("saved", [None, SAVED])
def test_offline_conversation_preserves_the_question_and_limits(monkeypatch, saved):
    monkeypatch.setenv("ROUTEWISE_AI_ENABLED", "false")
    app = open_chat(saved)
    topics = ("buffer", "window", "FedEx", "surcharges", "cutoff", "stress test")
    for index, question in enumerate(QUESTIONS):
        turn = ask(app, question)
        assert not turn["ai"] and turn["label"].startswith("Local guidance")
        text = turn["local"]
        if index < 6 or index == 11:
            if saved:
                assert str(DUE - timedelta(days=2)) in text
                assert "modeled days" in text and "simulated service risk" in text
                if index == 2:
                    assert "FedEx Ground" in text and "FedEx 2Day" in text
                if index in (5, 11):
                    assert "Severe regional disruption" in text and "Fastest" in text
            else:
                assert "origin ZIP" in text
                if index < 6:
                    assert topics[index] in text
        elif index == 6:
            assert "0.889" in text and "0.938" in text
        elif index == 7:
            assert "0.921" in text and "Brier" in text
        elif index == 8:
            assert "permissioned" in text and "untouched" in text
        elif index == 9:
            assert "Illustration only" in text and "2–4 day" in text
        else:
            assert "Public web research was not performed" in text and "divisor" in text
