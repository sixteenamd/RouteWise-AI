import json
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from src.ml.duration_artifact import load_duration_model


APP = Path(__file__).resolve().parents[1] / "app.py"


def test_historical_example_runs_reviewed_model_in_app():
    app = AppTest.from_file(APP).run().switch_page("app_pages/ml_predictions.py").run()
    assert not app.exception
    assert app.title[0].value == "Historical ML Demo"
    assert app.metric[0].value == "3.63 days"
    assert app.metric[1].value == "26.6%"

    app.button[0].click().run()

    assert not app.exception
    assert not app.error
    assert app.metric[2].value.endswith(" days")
    assert float(app.metric[2].value.split()[0]) > 0
    assert app.session_state["olist_duration_explanation"]["mae_days"] == 3.63

    app.number_input[1].set_value(2)
    app.button[0].click().run()
    assert "cannot exceed item count" in app.error[0].value
    assert "olist_duration_explanation" not in app.session_state


def test_artifact_digest_mismatch_is_rejected(tmp_path):
    (tmp_path / "manifest.json").write_text(json.dumps({"artifact_sha256": "0" * 64}))
    (tmp_path / "duration.skops").write_bytes(b"invalid")

    with pytest.raises(ValueError, match="reviewed manifest"):
        load_duration_model(tmp_path)
