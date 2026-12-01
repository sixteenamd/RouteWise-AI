from datetime import timedelta

import pandas as pd
import pytest

from src.ml.inference import predict
from src.ml.olist import FEATURES, prepare_orders
from src.ml.train import chronological_split, train_models


def test_delivery_labels_use_calendar_date_and_exclude_unresolved_orders():
    orders = pd.DataFrame({
        "order_id": ["same_day", "late", "unresolved", "bad_sequence"],
        "order_status": ["delivered", "delivered", "shipped", "delivered"],
        "order_purchase_timestamp": ["2018-01-01 12:00:00"] * 4,
        "order_delivered_carrier_date": ["2018-01-01", None, None, "2018-01-04"],
        "order_delivered_customer_date": [
            "2018-01-02 18:00:00", "2018-01-03 00:00:00", None, "2018-01-03 00:00:00",
        ],
        "order_estimated_delivery_date": ["2018-01-02"] * 4,
        **{name: [1] * 4 for name in FEATURES},
    })

    prepared = prepare_orders(orders)

    assert prepared["order_id"].tolist() == ["same_day", "late"]
    assert prepared["late"].tolist() == [0, 1]
    assert prepared["duration_days"].tolist() == [1.25, 1.5]
    assert set(prepared) - {"order_id", "purchase_at", "label_at", "late", "duration_days"} == set(FEATURES)


def test_late_arriving_labels_do_not_enter_earlier_splits():
    orders = pd.DataFrame({
        "order_id": ["train", "train_unseen", "validation", "validation_unseen", "gap", "holdout"],
        "purchase_at": pd.to_datetime([
            "2018-03-01", "2018-03-31", "2018-05-01",
            "2018-05-30", "2018-06-15", "2018-07-01",
        ]),
        "label_at": pd.to_datetime([
            "2018-03-31", "2018-04-01", "2018-06-30",
            "2018-07-01", "2018-06-30", "2018-07-05",
        ]),
        "late": [0, 1, 0, 1, 0, 1],
    })

    blocks = chronological_split(orders, "late")

    assert [block.order_id.tolist() for block in blocks] == [["train"], ["validation"], ["holdout"]]


def test_train_and_predict_without_api_key(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    rows = []
    for purchase in pd.to_datetime(["2018-02-01", "2018-05-01", "2018-08-01"]):
        for late in (0, 1):
            rows.append({
                **{name: 1 for name in FEATURES},
                "customer_state": "SP",
                "seller_state": "MG",
                "purchase_at": purchase,
                "label_at": purchase + timedelta(days=2 + late),
                "late": late,
                "duration_days": 2 + late,
            })
    frame = pd.DataFrame(rows)

    models, metrics = train_models(frame)
    predictions = predict(models, frame.tail(2))

    assert metrics["late"]["counts"] == {"train": 2, "validation": 2, "holdout": 2}
    assert predictions["late_probability"] == pytest.approx([0.5, 0.5])
    assert predictions["duration_days"] == pytest.approx([2.5, 2.5])
