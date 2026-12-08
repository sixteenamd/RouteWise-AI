import json
from pathlib import Path
from unittest.mock import Mock

from streamlit.testing.v1 import AppTest

from app_pages import routing_research
from src import offline_shipping_guidance

APP = Path(__file__).resolve().parents[1] / "app.py"


def page(name):
    return AppTest.from_file(APP).run().switch_page(f"app_pages/{name}.py").run()


def test_routing_view_handles_absent_bundle(monkeypatch, tmp_path):
    monkeypatch.setattr(routing_research, "BUNDLE", tmp_path / "missing.json")
    app = page("ml_predictions")
    app.radio(key="delivery_section").set_value("Model Lab & Methodology").run()
    app.radio(key="research_area").set_value("U.S. Last-Mile Routing").run()
    assert not app.exception
    assert "unavailable" in app.info[0].value


def test_research_switches_sequence_from_reviewed_contract(monkeypatch, tmp_path):
    path = tmp_path / "research.json"
    methods = {
        key: {"kendall_tau": 0.2, "edge_agreement": 0.4} for key in routing_research.METHODS
    }
    path.write_text(json.dumps({
        "schema_version": 1, "model_id": "test-fixture",
        "source_url": "https://registry.opendata.aws/amazon-last-mile-challenges/",
        "evaluation": {"all": {"routes": 1, "methods": methods}},
        "examples": [{
            "name": "Test fixture", "date": "2018-08-01", "metro": "Austin",
            "stops": [{"stop": str(i), "x_km": i, "y_km": i} for i in range(3)],
            "sequences": {"learned": [0, 2, 1], "nearest": [0, 1, 2], "zone_aware": [0, 1, 2]},
        }],
    }))
    monkeypatch.setattr(routing_research, "BUNDLE", path)
    app = page("ml_predictions")
    app.radio(key="delivery_section").set_value("Model Lab & Methodology").run()
    app.radio(key="research_area").set_value("U.S. Last-Mile Routing").run()
    assert not app.exception
    assert app.dataframe[1].value["stop"].tolist() == ["0", "2", "1"]
    app.selectbox[1].set_value("nearest").run()
    assert app.dataframe[1].value["stop"].tolist() == ["0", "1", "2"]


def test_public_usps_chart_filters_to_selected_product():
    app = page("ml_predictions")
    app.radio(key="delivery_section").set_value("Model Lab & Methodology").run()
    app.radio(key="research_area").set_value("Historical Industry Research").run()
    assert not app.exception
    assert len(app.dataframe[0].value) == 8
    initial = app.dataframe[0].value.copy()
    app.selectbox(key="industry_mail_product").set_value("Bound Printed Matter parcels").run()
    assert not app.exception
    assert not initial.equals(app.dataframe[0].value)


def test_offline_chat_works_without_credentials_and_supports_followups(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    app = page("recommendations")
    app.chat_input[0].set_value("Can I get a live quote?").run()
    assert not app.exception
    assert "unavailable" in app.session_state["guidance_messages"][-1][1]
    reply = Mock(return_value=("rates", "Mocked follow-up reply"))
    monkeypatch.setattr(offline_shipping_guidance, "guide", reply)
    app.chat_input[0].set_value("Why?").run()
    reply.assert_called_once_with("Why?", "rates", None, [], False)
    assert len(app.chat_message) == 4
    app.button[0].click().run()
    assert not app.chat_message


def test_integrated_bundle_renders_all_examples_and_reports_weaker_primary_score():
    app = page("ml_predictions")
    app.radio(key="delivery_section").set_value("Model Lab & Methodology").run()
    app.radio(key="research_area").set_value("U.S. Last-Mile Routing").run()
    assert not app.exception
    table = app.dataframe[0].value.set_index("Method")
    assert table.loc["Trained ranking model", "Kendall tau"] == -0.0151
    assert table.loc["Trained ranking model", "Directed edge match"] == "27.33%"
    assert table.loc["Zone-aware heuristic", "Directed edge match"] == "27.23%"
    assert "scored lower" in app.info[0].value
    assert any("not an on-demand route optimizer" in item.value for item in app.markdown)

    examples = json.loads(routing_research.BUNDLE.read_text())["examples"]
    assert len(examples) == 5
    for example in examples:
        app.selectbox[0].set_value(example["name"]).run()
        assert not app.exception
        for method, sequence in example["sequences"].items():
            app.selectbox[1].set_value(method).run()
            assert not app.exception
            assert app.dataframe[1].value["stop"].tolist() == [
                example["stops"][index]["stop"] for index in sequence
            ]
