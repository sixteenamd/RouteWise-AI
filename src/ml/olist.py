"""Build a purchase-time, order-level dataset from the original Olist ZIP."""

from zipfile import ZipFile

import pandas as pd

TARGETS = ("late", "duration_days")
CATEGORICAL = ["customer_state", "seller_state"]
NUMERIC = [
    "purchase_month", "purchase_weekday", "item_count", "seller_count",
    "known_weight_g", "missing_weight_count", "max_item_length_cm",
]
FEATURES = CATEGORICAL + NUMERIC


def load_orders(path):
    with ZipFile(path) as archive:
        def read(table, columns):
            with archive.open(f"olist_{table}_dataset.csv") as file:
                return pd.read_csv(file, usecols=columns)

        orders = read("orders", [
            "order_id", "customer_id", "order_status", "order_purchase_timestamp",
            "order_delivered_carrier_date", "order_delivered_customer_date",
            "order_estimated_delivery_date",
        ])
        customers = read("customers", ["customer_id", "customer_state"])
        items = read("order_items", ["order_id", "seller_id", "product_id"])
        sellers = read("sellers", ["seller_id", "seller_state"])
        products = read("products", ["product_id", "product_weight_g", "product_length_cm"])

    items = items.merge(sellers, on="seller_id", how="left", validate="many_to_one")
    items = items.merge(products, on="product_id", how="left", validate="many_to_one")
    items["missing_weight"] = items["product_weight_g"].isna()
    summary = items.groupby("order_id").agg(
        item_count=("product_id", "size"),
        seller_count=("seller_id", "nunique"),
        seller_state=("seller_state", "min"),
        known_weight_g=("product_weight_g", "sum"),
        missing_weight_count=("missing_weight", "sum"),
        max_item_length_cm=("product_length_cm", "max"),
    )
    summary.loc[summary["seller_count"].ne(1), "seller_state"] = "MULTIPLE_OR_UNKNOWN"
    summary.loc[summary["missing_weight_count"].eq(summary["item_count"]), "known_weight_g"] = float("nan")
    orders = orders.merge(customers, on="customer_id", how="left", validate="many_to_one")
    orders = orders.join(summary, on="order_id", validate="one_to_one")
    return prepare_orders(orders)


def prepare_orders(orders):
    """Use outcome events to construct labels and audit eligibility, never as features."""
    orders = orders.copy()
    purchase = pd.to_datetime(orders["order_purchase_timestamp"])
    handoff = pd.to_datetime(orders["order_delivered_carrier_date"])
    delivery = pd.to_datetime(orders["order_delivered_customer_date"])
    promised = pd.to_datetime(orders["order_estimated_delivery_date"])
    eligible = (
        orders["order_status"].eq("delivered")
        & delivery.ge(purchase)
        & (handoff.isna() | delivery.ge(handoff))
    )
    orders["purchase_at"] = purchase
    orders["label_at"] = delivery
    orders["purchase_month"] = purchase.dt.month
    orders["purchase_weekday"] = purchase.dt.dayofweek
    orders["late"] = (
        delivery.dt.normalize().gt(promised.dt.normalize())
        .astype("Int64").where(promised.notna())
    )
    orders["duration_days"] = (delivery - purchase).dt.total_seconds() / 86400
    return orders.loc[eligible, ["order_id", "purchase_at", "label_at", *FEATURES, *TARGETS]]
