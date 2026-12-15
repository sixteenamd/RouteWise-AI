"""Small, in-memory classroom fits. No access to application or artifact state."""
from dataclasses import dataclass
from math import ceil

import numpy as np
import pandas as pd
from sklearn import metrics
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import GradientBoostingRegressor, RandomForestClassifier, RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import ElasticNet, Lasso, LinearRegression, LogisticRegression, Ridge
from sklearn.model_selection import train_test_split
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from sklearn.tree import DecisionTreeClassifier, DecisionTreeRegressor

from src.ml_lab.data import SEED

REGRESSORS = ("Ridge", "Linear", "Lasso", "Elastic Net", "Tree", "Forest", "Boosting")
CLASSIFIERS = ("Logistic", "Tree", "Forest")
CATEGORIES = ("carrier", "service", "origin_region", "destination_region", "weather",
              "acceptance_month", "acceptance_weekday")
FEATURES = ("planned_calendar_days", "weather", "distance_miles", "weight_oz", "holiday_pressure",
            "length_in", "width_in", "height_in", *[col for col in CATEGORIES if col != "weather"])


@dataclass(frozen=True)
class Setup:
    objective: str = "duration"
    algorithm: str = "Ridge"
    columns: tuple = FEATURES[:5]
    split: str = "Chronological"
    cleaning: str = "Median"
    baseline: str = "Median"
    alpha: float = 1.0
    depth: int = 4
    trees: int = 20
    rate: float = 0.1

    def validate(self):
        if self.objective not in ("duration", "late"):
            raise ValueError("Choose duration or late.")
        if not self.columns or not set(self.columns).issubset(FEATURES):
            raise ValueError("Select input features available before delivery. Outcomes leak the answer.")
        if not (1 <= self.depth <= 12 and 5 <= self.trees <= 50 and
                0.001 <= self.alpha <= 100 and 0.01 <= self.rate <= 0.5):
            raise ValueError("Choose settings inside the experiment bounds.")
        late = self.objective == "late"
        if self.algorithm not in (CLASSIFIERS if late else REGRESSORS):
            raise ValueError("Choose an algorithm for this target.")
        if self.baseline not in (("Late rate", "Always on time") if late else ("Median", "Mean")):
            raise ValueError("Choose an appropriate baseline.")
        if self.split not in ("Random", "Chronological") or self.cleaning not in ("Median", "Drop"):
            raise ValueError("Choose a supported split and missing-value policy.")


def estimator(config):
    late = config.objective == "late"
    tree = DecisionTreeClassifier if late else DecisionTreeRegressor
    forest = RandomForestClassifier if late else RandomForestRegressor
    return {
        "Linear": LinearRegression(), "Ridge": Ridge(alpha=config.alpha, solver="lsqr"),
        "Lasso": Lasso(alpha=config.alpha), "Elastic Net": ElasticNet(alpha=config.alpha),
        "Logistic": LogisticRegression(C=1 / config.alpha, max_iter=500),
        "Tree": tree(max_depth=config.depth, random_state=SEED),
        "Forest": forest(max_depth=config.depth, n_estimators=config.trees, random_state=SEED, n_jobs=1),
        "Boosting": GradientBoostingRegressor(learning_rate=config.rate, max_depth=config.depth,
                                               n_estimators=config.trees, random_state=SEED),
    }[config.algorithm]


def partitions(data, config):
    config.validate()
    if len(data) > 1000:
        raise ValueError("Use at most 1,000 classroom rows.")
    known = data.dropna(subset=[config.objective])
    if config.cleaning == "Drop":
        known = known.dropna(subset=list(config.columns))
    # Only 2022–24 participate in splitting. Keep the same 2025 test cases out of both strategies.
    train = known[known.year < 2024]
    valid = known[known.year == 2024]
    if config.split == "Random":
        pool = known[known.year < 2025]
        train, valid = train_test_split(pool, test_size=len(valid), random_state=SEED,
                                        stratify=pool.late if config.objective == "late" else None)
    test = known[known.year == 2025]
    if min(len(train), len(valid), len(test)) < 10:
        raise ValueError("Insufficient examples in a split.")
    if config.objective == "late" and train.late.nunique() < 2:
        raise ValueError("Training needs both outcome classes.")
    return train, valid, test


def predict(model, frame, objective):
    if objective == "late":
        return model.predict_proba(frame)[:, 1]
    return model.predict(frame)


def scores(actual, predicted, objective):
    if objective == "duration":
        return {"MAE": metrics.mean_absolute_error(actual, predicted),
                "RMSE": metrics.root_mean_squared_error(actual, predicted),
                "R²": metrics.r2_score(actual, predicted) if np.var(actual) > 0 else None}
    both = len(np.unique(actual)) == 2
    return {"Brier": metrics.brier_score_loss(actual, predicted),
            "Average precision": metrics.average_precision_score(actual, predicted) if both else None,
            "ROC-AUC": metrics.roc_auc_score(actual, predicted) if both else None}


def threshold_scores(actual, probability, threshold):
    if not 0 <= threshold <= 1:
        raise ValueError("Use a threshold between zero and one.")
    tn, fp, fn, tp = metrics.confusion_matrix(actual, np.asarray(probability) >= threshold, labels=[0, 1]).ravel()

    def ratio(n, d):
        return n / d if d else None

    return {"TN": tn, "FP": fp, "FN": fn, "TP": tp,
            "Accuracy": ratio(tp + tn, len(actual)), "Precision": ratio(tp, tp + fp),
            "Recall": ratio(tp, tp + fn), "Specificity": ratio(tn, tn + fp),
            "F1": ratio(2 * tp, 2 * tp + fp + fn)}


def evaluate(model, frame, config, constant):
    actual = frame[config.objective].to_numpy()
    prediction = predict(model, frame[list(config.columns)], config.objective)
    return {"actual": actual, "prediction": prediction,
            "model": scores(actual, prediction, config.objective),
            "baseline": scores(actual, np.full(len(frame), constant), config.objective)}


def run(data, config):
    train, valid, test = partitions(data, config)
    categorical = [c for c in config.columns if c in CATEGORIES]
    numeric = [c for c in config.columns if c not in CATEGORIES]
    transforms = ColumnTransformer([
        ("category", OneHotEncoder(handle_unknown="ignore", sparse_output=False), categorical),
        ("number", make_pipeline(SimpleImputer(strategy="median", add_indicator=True), StandardScaler()), numeric),
    ])
    model = make_pipeline(transforms, estimator(config))
    target = train[config.objective]
    model.fit(train[list(config.columns)], target)
    constant = {"Median": target.median(), "Mean": target.mean(), "Late rate": target.mean(),
                "Always on time": 0.0}[config.baseline]
    return {"config": config, "model": model, "constant": constant, "sizes": (len(train), len(valid), len(test)),
            "training": evaluate(model, train, config, constant),
            "validation": evaluate(model, valid, config, constant)}


def finalize(data, result):
    config = result["config"]
    test = partitions(data, config)[2]
    return evaluate(result["model"], test, config, result["constant"])


def radius(errors, coverage):
    rank = ceil((len(errors) + 1) * coverage)
    if not 1 <= rank <= len(errors) or len(errors) < 100 or not np.isfinite(errors).all():
        raise ValueError("Choose a supported quantile and at least 100 finite calibration residuals.")
    return float(np.sort(np.abs(errors))[rank - 1])


def failure_pair(name):
    """Controlled interventions on the same seeded nonlinear toy problem."""
    rng = np.random.default_rng(SEED)
    x = rng.uniform(-2, 2, (520, 1))
    y = 2 + x[:, 0] ** 2 + rng.normal(0, 0.65, len(x))
    if name in ("Class imbalance", "Poor calibration"):
        p = 1 / (1 + np.exp(3 - 2 * x[:, 0]))
        actual = rng.binomial(1, p)
        altered = np.zeros(len(p)) if name == "Class imbalance" else p ** 3
        return pd.DataFrame([scores(actual, prob, "late") | threshold_scores(actual, prob, 0.5)
                             for prob in (p, altered)], index=["Generator probability", name])
    damaged = x.copy()
    target = y.copy()
    reference = Ridge(alpha=0.1)
    challenger = Ridge(alpha=0.1)
    if name == "Overfitting":
        reference = DecisionTreeRegressor(max_depth=4, random_state=SEED)
        challenger = DecisionTreeRegressor(random_state=SEED)
    elif name == "Distribution shift":
        target[120:] += 2
    elif name == "Corrupted data":
        damaged[120::3] *= 3
    full = np.column_stack((x, x ** 2))
    changed = np.column_stack((damaged, damaged ** 2))
    if name == "Underfitting":
        changed = x
    elif name == "Feature removal":
        changed = np.ones_like(x)
    elif name == "Target leakage":
        changed = np.column_stack((full, y))
    rows = []
    for model, inputs, labels in ((reference, full, y), (challenger, changed, target)):
        model.fit(inputs[:120], labels[:120])
        residual = np.abs(labels - model.predict(inputs))
        rows.append({"Training MAE": residual[:120].mean(), "Validation MAE": residual[120:].mean()})
    return pd.DataFrame(rows, index=["Reference", name])
