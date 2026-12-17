"""Functional acceptance tests on local records and the stateless Responses protocol."""

import json
from dataclasses import asdict
from unittest.mock import Mock

import pytest

from src.education import analyst_tools as tools, openai_intent as ai
from src.education.business import Query, analyze
from src.education.demo_history import new_demo_history
from src.education.history import History
from test_conversation import completion, open_chat, submit
from test_educational_mvp import record

QUESTIONS = [
    "From my shipments, what is my average spending on shipping packages?",
    "How much have I spent on shipping?",
    "Which carrier do I spend the most money on?",
    "What is my average shipping cost with UPS?",
    "How does that compare to FedEx?",
    "What was my most expensive shipment?",
    "Which destination costs me the most?",
    "How much did I spend last month?",
    "How does that compare to the previous month?",
    "Why have my shipping expenses increased?",
    "What percentage of my shipments arrive late?",
    "Which carrier is the most reliable?",
    "What is my average delivery time?",
    "How can I reduce my shipping expenses?",
    "What would you recommend based on my shipment history?",
    "How much could I save if I reduced my shipping costs by 10%?",
    "Show me a chart of my shipping expenses.",
    "What are the three biggest problems with my shipping strategy?",
    "What happens if I need delivery two days earlier?",
    "Which carrier should I choose for my current shipment?",
    "Why did RouteWise recommend that carrier?",
    "How does your predictive model work?",
    "Why did you choose Ridge regression?",
    "How accurate are your predictions?",
    "Explain the difference between MAE and RMSE.",
    "What are the limitations of RouteWise AI?",
    "Where can I find my shipment history?",
    "What information do you need to improve my shipping recommendations?",
    "Give me an executive summary of my shipping performance.",
    "If you were managing my shipping department, what would you change?",
]


EXPECTED = [
    "$52.32",
    "$12,869.87",
    "USPS · $6,498.82",
    "$42.46",
    "−$9.72",
    "$386.70",
    "CO · $2,251.87",
    "$1,547.33",
    "−$691.24",
    "did not increase",
    "32.5%",
    "73.2%",
    "4.66 days",
    "ground quotes",
    "Reconcile invoices",
    "$1,286.99",
    "2026-12",
    "78 of 240",
    "Before",
    "Balanced",
    "modeled",
    "Ridge",
    "0.889",
    "0.921",
    "squares",
    "synthetic",
    "My Shipments",
    "all-in quotes",
    "$12,869.87",
    "Audit CA",
]


def selection(operation):
    query = isinstance(operation, Query)
    args = asdict(operation) if query else {"topic": operation}
    return {
        "status": "completed",
        "output": [
            dict(
                type="function_call",
                call_id="call_synthetic",
                name="analyze_history" if query else "routewise",
                arguments=json.dumps(args),
            )
        ],
    }


@pytest.mark.parametrize("profile", ["summit", "empty", "personal", "incomplete"])
def test_acceptance_sequence(profile, tmp_path, monkeypatch):
    """Each local result also goes through a simulated Responses call + current-turn grounding."""
    from test_assistant_advisor import SAVED
    from src.education.assistant_tools import collect
    from src.education import conversation as chat

    store = new_demo_history("demo") if profile == "summit" else History("private-id")
    if profile in ("personal", "incomplete"):
        store.save(record(price=None))
        store.save(record(price_basis="User-entered quote", price=500))
    if profile == "personal":
        store.save(record())
        store.save(record(price=0))
    active = SAVED if profile in ("summit", "personal") else None
    snapshot = store.records()
    prior = scenario = previous = None
    for i, (q, expected) in enumerate(zip(QUESTIONS, EXPECTED), 1):
        choice = tools.local_call(q, previous, prior, store.demo)
        settings = ai.Settings(
            True, "fake-secret", ai.MODEL, 100, str(tmp_path / f"{i}.db"), conversation=True
        )
        post = Mock(return_value=selection(choice.query or choice.topic))
        monkeypatch.setattr(ai, "post", post)
        call = tools.choose(settings, "session", "select", q, previous, prior, [], bool(active), store.demo)
        if call.query:
            ev, report = tools.history_answer(store, call.query)
            assert report and report["source"].startswith("Fictional" if store.demo else "Personal")
            if i == 17 and store.demo:
                assert len(report["table"]) == 7
            if not store.demo:
                assert "$12,869.87" not in ev.local_text and "$500" not in ev.local_text
                if i == 1:
                    expected = "$6.12" if profile == "personal" else "No recorded payments"
                elif not snapshot:
                    expected = "history is empty"
                elif not report["table"] or not any(row["Included"] for row in report["table"]):
                    expected = "No "
                else:
                    expected = "Review" if call.query.metric == "strategy" else "$12.25"
                    if i == 16:
                        expected = "Hypothetical"
        else:
            assert 19 <= i <= 28, q
            ev = collect(call.topic, q, prior=prior, shipment=active, scenario=scenario, store=store)
            if not active and 19 <= i <= 21:
                assert ev.facts.get("missing")
                expected = "ZIP"
        assert expected.lower() in ev.local_text.lower(), (i, q, ev.local_text)
        assert "Compare carriers using the package's packed" not in ev.local_text
        post.return_value = completion(
            "{{aggregate}}"
            if call.query
            else "{{follow_up}}"
            if ev.facts.get("follow_up")
            else "{{decision}}"
            if ev.facts.get("services")
            else "{{metric0}}"
            if ev.facts.get("evaluation")
            else "Check the local project documentation."
        )
        text = chat.respond(settings, "session", "explain", q, ev.facts, ev.sources, [], call=call.item)
        assert post.call_count == 2 and "{{" not in text
        if call.query:
            assert text == report["lines"][0]
        elif ev.facts.get("services"):
            assert ev.facts["reason"] in text
        prior, previous, scenario = ev.topic, call.query, ev.scenario or scenario
    assert snapshot == store.records() and len(QUESTIONS) == len(EXPECTED) == 30


def configure(monkeypatch, tmp_path):
    for k, v in dict(ENABLED="true", CONVERSATION="true", BUDGET_DB=str(tmp_path / "budget.db")).items():
        monkeypatch.setenv("ROUTEWISE_AI_" + k, v)
    monkeypatch.setenv("OPENAI_API_KEY", "test-only")
    app = open_chat()
    app.session_state["summit_history"] = new_demo_history("not-in-payload")
    app.run()
    return app


def test_unseen_provider_choice_context_charts_and_reruns(monkeypatch, tmp_path):
    post = Mock()
    monkeypatch.setattr(ai, "post", post)
    app = configure(monkeypatch, tmp_path)
    post.side_effect = [
        selection(Query("average")),
        completion("{{aggregate}} Check the payment count."),
        selection(Query("average", carrier="UPS")),
        completion("{{aggregate}}"),
        selection(Query("average", carrier="UPS", other="FEDEX")),
        completion("{{aggregate}} {{finding0}} {{finding1}}"),
    ]
    assert "$52.32" in submit(app, "What does a typical dispatch set our shop back?")["ai"]
    app.run()
    assert post.call_count == 2
    assert "$42.46" in submit(app, "What about UPS?")["ai"]
    last = submit(app, QUESTIONS[4])
    assert "$52.18" in last["ai"] and "−$9.72" in last["ai"] and "18.6%" in last["ai"]
    assert len(last["report"]["table"]) == 2 and len(app.get("download_button")) == 3
    payloads = [c.args[1] for c in post.call_args_list]
    assert json.loads(payloads[4]["input"])["previous"]["carrier"] == "UPS"
    for first, second in zip(payloads[::2], payloads[1::2]):
        assert first["parallel_tool_calls"] is False and first["tool_choice"] == "required"
        assert all(t["strict"] and not t["parameters"]["additionalProperties"] for t in first["tools"])
        assert first["store"] is second["store"] is False and "tools" not in second
        _, item, output = second["input"]
        assert output["type"] == "function_call_output" and item["call_id"] == output["call_id"]
    for private in ["not-in-payload", "destination_zip", "90210", "tracking_number", "test-only"]:
        assert private not in str(payloads)
    next(b for b in app.button if b.label == "Clear conversation").click().run()
    assert app.session_state["guidance_query"] is None and post.call_count == 6


@pytest.mark.parametrize(
    "failure",
    [
        TimeoutError(),
        ai.Unavailable(ai.LIMIT),
        selection("arbitrary_sql"),
        {"status": "completed", "output": []},
        selection(Query("total"))["output"][0],
    ],
)
def test_selection_failure_no_retry(failure, monkeypatch, tmp_path):
    post = Mock(side_effect=[failure])
    monkeypatch.setattr(ai, "post", post)
    app = configure(monkeypatch, tmp_path)
    answer = submit(app, QUESTIONS[0])
    assert "$52.32" in answer["local"] and "Local fallback" in answer["label"]
    submit(app, "What about UPS?")
    assert post.call_count == 1 and not answer["ai"]


@pytest.mark.parametrize(
    "extra",
    [
        dict(owner="other"),
        dict(start="2030-02-30"),
        dict(other="UPS"),
        dict(carrier="ALL"),
        dict(service="AIR"),
        dict(amount=True, scenario="percent_change"),
        dict(sort="sql"),
    ],
)
def test_reject_untrusted_arguments(extra):
    body = selection(Query("total"))
    body["output"][0]["arguments"] = json.dumps(asdict(Query("total")) | extra)
    with pytest.raises((ValueError, TypeError)):
        tools.decode(body)
    body = selection(Query("total"))
    body["output"] *= 2
    with pytest.raises(ValueError):
        tools.decode(body)


def test_scenarios_and_filter_continuity():
    from src.education.assistant_scenarios import prepare_turn, Scenario

    store = new_demo_history("demo")
    q = tools.offline_query("What was my typical postage last month?", demo=True)
    q = tools.offline_query("What about UPS?", q, True)
    assert q.period == "last_month" and q.carrier == "UPS"
    q = tools.offline_query("How does that compare to FedEx?", q, True)
    assert q.other == "FEDEX" and q.period == "last_month"
    assert "weights" in " ".join(
        analyze(store, tools.offline_query("Which one should I use more often?", q))["lines"]
    )
    for text, expected in [
        ("What if shipping costs increased by 10%?", "$14,156.86"),
        ("What if I shipped 100 additional packages next month?", "$5,231.65"),
        ("What if I reduced my average cost by $5 per shipment?", "floored"),
        ("What if I switched from UPS to FedEx?", "match"),
        ("What if I switched all eligible shipments to ground shipping?", "match"),
        ("How much could I save annually?", "annual volume"),
    ]:
        assert expected.lower() in analyze(store, tools.offline_query(text))["lines"][0].lower()
    saved = {"weight": 8}
    s, _ = prepare_turn("What if I reduced my package weight by two pounds?", "general", Scenario(), saved)
    assert saved["weight"] == 8 and s.fields["weight"] == 6


def test_financial_definitions_and_date_boundaries():
    store = History("isolated")
    for p in [0, 2, 6, 8, 100, None]:
        store.save(record(price=p))
    store.save(record(price_basis="User-entered quote", price=900))
    store.save(
        record(price=None, original_price_estimate={"basis": "Educational price estimate", "amount": 70})
    )
    for metric, expected in {
        "average": 23.2,
        "total": 116,
        "monthly": 116,
        "median": 6,
        "minimum": 0,
        "maximum": 100,
        "outliers": 1,
        "per_lb": 11.6,
        "weight": 2,
        "volume": 8,
        "quote": 900,
        "estimate": 70,
        "dimensions": 14,
        "risk": 0.3,
    }.items():
        result = analyze(store, Query(metric))
        assert list(result["table"][0].values())[-1] == pytest.approx(expected)
    assert not analyze(store, Query("total", end="2000-01-01"))["table"]
    assert "No matching" in analyze(store, Query("commitment"))["lines"][0]
    assert "8 matching shipments · 3 excluded" in analyze(store, Query("average"))["lines"][-1]


def test_prevent_unsupported_claims_and_double_charges(monkeypatch, tmp_path):
    post = Mock(side_effect=[selection(Query("average")), completion("{{aggregate}} You will save $99.")])
    monkeypatch.setattr(ai, "post", post)
    app = configure(monkeypatch, tmp_path)
    turn = submit(app, QUESTIONS[0])
    assert "$52.32" in turn["local"] and not turn["ai"] and "Local fallback" in turn["label"]
    app.run()
    assert post.call_count == 2
