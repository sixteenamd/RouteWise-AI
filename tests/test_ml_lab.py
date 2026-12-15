from pathlib import Path

import numpy as np
import pytest
from streamlit.testing.v1 import AppTest

from app_pages.lab.playground import FAILURES
from app_pages.lab.research import TOPICS
from src.ml_lab.curriculum import LESSONS
from src.ml_lab.data import FIELDS, clean_cases, evidence, practice_data
from src.ml_lab.experiments import (
    CLASSIFIERS, REGRESSORS, Setup, failure_pair, finalize, partitions, radius, run, scores, threshold_scores,
)
from src.us_prediction.train import interval_radius

APP = Path(__file__).resolve().parents[1] / "app.py"


def open_lab():
    app = AppTest.from_file(APP, default_timeout=20).run()
    return app.switch_page("app_pages/machine_learning_lab.py").run()


def chapter(app, number):
    field = app.selectbox(key="lab_menu")
    field.select(f"{number}. {LESSONS[number-1].title}").run()
    assert not app.exception and not app.warning
    assert app.expander[0].label == "Technical Deep Dive"
    assert any(item.value == LESSONS[number-1].technical for item in app.markdown)
    return app


def click(app, label):
    next(b for b in app.button if b.label == label).click().run()
    assert not app.exception and not app.warning


def test_independent_navigation_and_takeaways():
    app = AppTest.from_file(APP, default_timeout=20).run()
    app.session_state["lab_complete"] = {0, 7}
    app.session_state["lab_answer_0"] = "obsolete"
    app.session_state["lab_location"] = "Course overview"
    app.session_state["lab_menu"] = "removed section"
    app.switch_page("app_pages/machine_learning_lab.py").run()
    assert app.title[0].value == "Machine Learning Lab"
    assert "shipment" not in app.session_state
    assert not app.exception
    assert "lab_complete" not in app.session_state and "lab_answer_0" not in app.session_state
    click(app, "Explore the Curriculum")
    assert len(LESSONS) == 16
    assert {b.label for b in app.button} == {f"{i}. {lesson.title}" for i, lesson in enumerate(LESSONS, 1)}
    click(app, "13. Stress the forecast")
    click(app, "Previous chapter")
    assert app.selectbox(key="lab_menu").value.startswith("12.")
    click(app, "Next chapter")
    assert app.selectbox(key="lab_menu").value.startswith("13.")
    for number, lesson in enumerate(LESSONS, 1):
        chapter(app, number)
        assert any(lesson.takeaway in item.value for item in app.markdown)
        assert not any("Knowledge check" in item.value for item in app.markdown)
        assert not app.get("progress")
        assert not any((item.key or "").startswith("lab_answer_") for item in app.radio)
        assert Path(APP.parent / lesson.source).is_file()
    assert "education_result" not in app.session_state
    click(app, "Technical methodology and sources")
    click(app, "3. " + LESSONS[2].title)
    assert app.selectbox(key="lab_menu").value.startswith("3.")
    chapter(app, 9)
    click(app, "Research dashboard")
    for topic in TOPICS:
        app.selectbox[1].select(topic).run()
        assert not app.exception and not app.warning, topic


def test_data_and_feature_displays():
    app = chapter(open_lab(), 2)
    app.selectbox(key="lab_filter_carrier").select("UPS").run()
    assert set(app.dataframe[0].value.carrier) == {"UPS"}
    for mode in ("Dictionary", "Frequencies"):
        app.radio[0].set_value(mode).run()
        assert not app.exception
    chapter(app, 4)
    for mode in ("Boxplot", "Relationships", "Correlation", "Frequency", "Late share"):
        next(s for s in app.selectbox if s.label == "Analysis").select(mode).run()
        assert not app.exception
    chapter(app, 5)
    for mode in ("Standardized", "One-hot", "Full vector"):
        app.radio[0].set_value(mode).run()
        assert not app.exception and not app.warning
    assert "categorical__carrier_USPS" in app.dataframe[0].value.index


def test_interactive_models_and_locked_project():
    app = chapter(open_lab(), 7)
    app.session_state["education_result"] = {"selection": "preserve"}
    click(app, "Run experiment")
    app.radio[0].set_value("Residuals").run()
    assert not app.exception
    chapter(app, 8)
    click(app, "Run experiment")
    before = app.dataframe[1].value.copy()
    app.slider[0].set_value(0.1).run()
    assert not app.dataframe[1].value.equals(before)
    for view in ("Precision–recall", "Calibration"):
        app.radio[0].set_value(view).run()
        assert not app.exception
    for n in (6, 11, 12):
        chapter(app, n)
        click(app, "Run experiment")
        assert app.dataframe
    chapter(app, 16)
    for key in ("duration", "late"):
        app.radio[0].set_value(key).run()
        click(app, "Run experiment")
        click(app, "Finalize choice and evaluate 2025")
        assert app.get("download_button")
        assert "Test model" in app.session_state["lab_project_" + key + "_final"]
        assert not any(b.label == "Run experiment" for b in app.button)
    assert app.session_state["education_result"] == {"selection": "preserve"}


def test_academic_sample_and_cleaning():
    sample = evidence("sample.csv")
    assert set(sample) == set(FIELDS)
    assert sample.simulation_year.value_counts().tolist() == [200] * 4
    assert sample.duration_days.isna().equals(sample.deadline_missed.isna())
    raw, kept, repaired = clean_cases(True, True, True)
    assert len(raw) == 10 and set(kept.id) == set("ABDG") and repaired == 1
    assert clean_cases(False, False, False)[1].id.tolist() == ["A", "G"]


@pytest.mark.parametrize("objective,models,base", [("duration", REGRESSORS, "Median"), ("late", CLASSIFIERS, "Late rate")])
def test_isolated_training(objective, models, base):
    data = practice_data()
    for name in models:
        setup = Setup(objective, name, baseline=base, depth=3, trees=10, split="Random")
        train, valid, test = partitions(data, setup)
        assert train.year.max() == valid.year.max() == 2024 and test.year.min() == 2025
        assert train.index.intersection(valid.index).empty
        result = run(data, setup)
        assert "test" not in result
        first = finalize(data, result)
        np.testing.assert_allclose(first["prediction"], finalize(data, run(data, setup))["prediction"])
        assert all(np.isfinite(list(first["model"].values())))


def test_scoring_and_safeguards():
    loss = scores([1, 4], [2, 2], "duration")
    assert loss["MAE"] == 1.5 and loss["RMSE"] == pytest.approx(np.sqrt(2.5))
    assert scores([0, 1], [0.2, 0.6], "late")["Brier"] == pytest.approx(0.1)
    assert scores([0, 0], [0.2, 0.6], "late")["ROC-AUC"] is None
    assert threshold_scores([0, 1], [0.3, 0.4], 0.8)["Precision"] is None
    errors = np.arange(100)
    assert radius(errors, 0.9) == interval_radius(errors, np.zeros(100)) == 90
    for bad in (Setup(columns=("late",)), Setup(columns=()), Setup(trees=200), Setup(depth=15)):
        with pytest.raises(ValueError):
            run(practice_data(), bad)
    for name in FAILURES:
        table = failure_pair(name)
        assert len(table) == 2 and not table.iloc[0].equals(table.iloc[1])


def test_pinned_model_failure_does_not_break_navigation(monkeypatch, tmp_path):
    from src.us_simulation import lab

    monkeypatch.setattr(lab, "BUNDLE", tmp_path / "absent")
    app = open_lab()
    app.selectbox[0].select("5. Engineer model inputs").run()
    assert app.warning and not app.exception
    chapter(app, 3)


def test_project_rejects_leakage_and_stale_results():
    app = chapter(open_lab(), 16)
    features = app.multiselect[0].value
    app.multiselect[0].set_value([*features, "late"]).run()
    assert app.warning and not any(b.label == "Run experiment" for b in app.button)
    app.multiselect[0].set_value(["weight_oz"]).run()
    click(app, "Run experiment")
    assert any(b.label.startswith("Finalize") for b in app.button)
    app.multiselect[0].set_value(["service"]).run()
    assert not any(b.label.startswith("Finalize") for b in app.button)


def test_training_only_imputation_and_calibration():
    data = practice_data()
    config = Setup(columns=("weight_oz",))
    train, _, _ = partitions(data, config)
    changed = data.copy()
    changed.loc[changed.year >= 2024, "weight_oz"] = 300
    transform = run(changed, config)["model"][0].named_transformers_["number"]
    assert transform[0].statistics_[0] == train.weight_oz.median()
    assert radius(np.arange(150), .95) > radius(np.arange(150), .8)
    with pytest.raises(ValueError):
        radius(np.arange(20), .9)


def test_pinned_inference_and_protected_files():
    from hashlib import sha256
    from app_pages.lab.workflow import example_inputs
    from src.us_simulation.lab import load_public_simulation
    from src.education.prediction import evaluate_shipment
    from datetime import date, timedelta

    root = APP.parent
    paths = sorted((root / "models").rglob("*")) + sorted((root / "references").glob("*"))
    def digests():
        return {p: sha256(p.read_bytes()).digest() for p in paths if p.is_file()}

    before = digests()
    day = date.today() + timedelta(days=2)
    parcel = dict(origin_zip="90210", destination_zip="80202", shipping_date=day, priority="Balanced",
                  length=14, width=10, height=8, weight=8, mode="Personal")
    expected = evaluate_shipment(load_public_simulation()[0], parcel, "CA", "CO")[0]
    observed, *_ = example_inputs("90210 → 80202", 8, ("USPS", "GROUND_ADVANTAGE"), "Snowstorm", day)
    assert observed == expected["scenarios"]["Snowstorm"]
    run(practice_data(), Setup())
    assert before == digests()
