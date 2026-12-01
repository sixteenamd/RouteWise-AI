"""Explore delay changes on pre-holdout Olist orders only."""

import argparse
import json
from zipfile import ZipFile

import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from src.ml.olist import CATEGORICAL, NUMERIC, load_orders

VALIDATION_END = "2018-06-01"


def basket_features(path):
    with ZipFile(path) as archive:
        with archive.open("olist_order_items_dataset.csv") as file:
            items = pd.read_csv(file, usecols=["order_id", "order_item_id", "product_id"])
        with archive.open("olist_products_dataset.csv") as file:
            products = pd.read_csv(file, usecols=[
                "product_id", "product_category_name", "product_length_cm",
                "product_width_cm", "product_height_cm",
            ])
    rows = items.merge(products, on="product_id", how="left", validate="many_to_one")
    rows["item_volume"] = (
        rows["product_length_cm"] * rows["product_width_cm"] * rows["product_height_cm"]
    )
    rows = rows.sort_values("order_item_id", kind="stable")
    result = rows.groupby("order_id").agg(
        category_count=("product_category_name", "nunique"),
        max_item_volume=("item_volume", "max"),
    )
    first = rows.drop_duplicates("order_id").set_index("order_id")
    return result.join(first["product_category_name"], validate="one_to_one")


def run(path):
    orders = load_orders(path).dropna(subset=["late"])
    orders = orders.loc[orders["purchase_at"].lt(VALIDATION_END)]
    orders = orders.join(basket_features(path), on="order_id", validate="one_to_one")
    purchase, observed = orders["purchase_at"], orders["label_at"]
    train = orders.loc[purchase.lt("2018-02-01") & observed.lt("2018-02-01")]
    calibration = orders.loc[
        purchase.ge("2018-02-01") & purchase.lt("2018-03-01") & observed.lt("2018-04-01")
    ]
    validation_cohort = orders.loc[purchase.ge("2018-04-01")]
    validation = validation_cohort.loc[validation_cohort["label_at"].lt("2018-07-01")]
    actual = validation["late"].astype(int)

    def scores(probability):
        return {
            "average_precision": average_precision_score(actual, probability),
            "roc_auc": roc_auc_score(actual, probability),
            "brier": brier_score_loss(actual, probability),
            "mean_probability": float(pd.Series(probability).mean()),
        }

    report = {
        "splits": {
            name: {"orders": len(frame), "late_rate": float(frame["late"].mean())}
            for name, frame in (("train", train), ("calibration", calibration), ("validation", validation))
        },
        "observation_cutoff": {},
        "validation": {"prior": scores([float(train["late"].mean())] * len(validation))},
    }
    for cutoff in ("2018-06-15", "2018-07-01", "2018-08-01"):
        cohort = validation_cohort.loc[validation_cohort["label_at"].lt(cutoff)]
        report["observation_cutoff"][cutoff] = {
            "orders": len(cohort), "late_rate": float(cohort["late"].mean()),
        }

    for name, expanded, balanced in (
        ("logistic", False, False),
        ("basket_logistic", True, False),
        ("weighted_basket_logistic", True, True),
    ):
        categorical = CATEGORICAL + (["product_category_name"] if expanded else [])
        numeric = NUMERIC + (["category_count", "max_item_volume"] if expanded else [])
        transformer = ColumnTransformer([
            ("categorical", make_pipeline(SimpleImputer(strategy="most_frequent"),
                                         OneHotEncoder(handle_unknown="ignore")), categorical),
            ("numeric", make_pipeline(SimpleImputer(strategy="median", add_indicator=True),
                                     StandardScaler()), numeric),
        ])
        model = make_pipeline(
            transformer,
            LogisticRegression(max_iter=500, class_weight="balanced" if balanced else None),
        )
        model.fit(train, train["late"].astype(int))
        report["validation"][name] = scores(model.predict_proba(validation)[:, 1])

        # The calibrator sees only the February cohort and logits from a frozen model.
        sigmoid = LogisticRegression()
        sigmoid.fit(model.decision_function(calibration).reshape(-1, 1), calibration["late"].astype(int))
        calibrated = sigmoid.predict_proba(model.decision_function(validation).reshape(-1, 1))[:, 1]
        report["validation"][f"{name}_calibrated"] = scores(calibrated)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--olist-zip", required=True)
    print(json.dumps(run(parser.parse_args().olist_zip), indent=2, allow_nan=False))
