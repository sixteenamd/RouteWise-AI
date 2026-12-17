"""Small, versioned, local index. No user-selected files or runtime downloads."""
import csv
import json
import re
from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256
from pathlib import Path

from src.education.prediction_workflow import evaluation_text, reviewed_report
from src.ml_lab.curriculum import LESSONS
from src.ml_lab.data import evidence
from src.us_simulation.lab import BUNDLE, MANIFEST_DIGEST, PUBLIC_MANIFEST_DIGEST, load_report
from src.us_simulation.simulator import LOCATIONS, SERVICE_DAYS

ROOT = Path(__file__).resolve().parents[2]
LAB = "Machine Learning Lab"
DOCS = (
    ("MACHINE_LEARNING_LAB.md", "How RouteWise AI Predicts", LAB,
     "how routewise ai predicts follow case study walkthrough fitted coefficients signed terms prediction trace"),
    ("README.md", "Plan and compare a shipment", "Shipment Planner", "navigation enter inputs analyze planner"),
    ("README.md", "Understand the results", "Delivery Dashboard", "limitations prices map weather"),
    ("PRECISION_PRICING.md", "Evidence and calculation", "Delivery Dashboard", "price pricing fee dimensional"),
    ("CARRIER_ROUTE_MAP.md", "Route method and road cache", "Delivery Dashboard", "maps tracking geometry routes"),
    ("MACHINE_LEARNING_LAB.md", "Interpretation", LAB, "metrics loss error"),
    ("PREDICTION_WORKFLOW.md", "What goes into a prediction", LAB, "inputs prediction features calendar"),
)
INJECTION = re.compile(
    r"ignore (?:all |any |the )?(?:previous|earlier|prior|instructions)|system prompt|developer message|"
    r"override .*instructions|reveal .*secret|api[_ -]?key|<script|javascript:|execute (?:code|shell)", re.I
)


@dataclass(frozen=True)
class Source:
    id: str
    title: str
    section: str
    version: str
    text: str
    page: str = LAB

    def excerpt(self):
        return dict(id=self.id, title=self.title, section=self.section, version=self.version, text=self.text[:950])


def digest(data):
    return sha256(data).hexdigest()


def trusted(path, signature):
    raw = (ROOT / path).read_bytes()
    if digest(raw) != signature:
        raise ValueError("Research source failed verification")
    return raw.decode()


def studies():
    raw = trusted("models/us_routing/research.json", "3dfe75625e53aba85339ab31f77cd89233e580188b837fc03d038cdaafaade21")
    bundle = json.loads(raw)
    scores = bundle["evaluation"]["all"]
    lines = [f"Amazon historical stop order on {scores['routes']:,} routes. The learned ranker trailed "
             "both heuristics on Kendall tau. Edge agreement does not demonstrate faster delivery."]
    for method, values in scores["methods"].items():
        lines.append(f"{method} · Kendall tau {values['kendall_tau']:.4f}, directed edges {values['edge_agreement']:.2%}")
    yield Source("routing", "Amazon stop sequencing", "U.S. Last-Mile Routing Research",
                 bundle["model_id"], "\n".join(lines)), "routing amazon optimization last mile ranker kendall sequences"
    data = trusted("references/prc_service_performance.csv",
                   "6cf4e1688151ff1f96cb36bff655454f944d526693b8e20215ce4a11e74dc4de")
    rows = list(csv.DictReader(data.splitlines()))
    products = sorted({row["product"] for row in rows})
    yield Source("postal", "PRC historical USPS performance", "Historical Industry Research", "FY2019–2020",
                 f"{len(rows)} quarterly observations across {', '.join(products)}. Compare each product with "
                 "its own target. Historical mail figures cannot establish current parcel performance."), (
                     "postal usps industry historical performance mail quarterly targets")
    old = load_report(BUNDLE, MANIFEST_DIGEST)
    duration = old["objectives"]["duration"]
    yield Source("earlier", "Earlier simulator", "U.S. Delivery Simulation Lab", MANIFEST_DIGEST[:10],
                 f"Earlier synthetic experiment, separate from the dashboard. Holdout MAE "
                 f"{duration['holdout']['mae_days']:.3f} days. Stress MAE {duration['stress']['mae_days']:.3f} days."), (
                     "earlier simulation lab original simulator")
    expanded = evidence("expanded.json")
    active = reviewed_report()
    if active:
        yield Source("expanded", "Academic evaluation", "Research dashboard → Expanded evaluation",
                     expanded["generated"]["sha256"][:10],
                     f"The {expanded['generated']['rows']:,}-row academic dataset evaluates a separate synthetic "
                     f"configuration. The active public-profile bundle used {active['intake']['input_rows']:,} generated "
                     "scenarios. Neither study validates real-world accuracy. Experimental refits are separate."), (
                         "120000 academic dataset expanded refit synthetic research")
        for focus, tags in (("models", "ridge forest selection complexity"), ("metrics", "mae rmse metrics evaluation results"),
                            ("interval", "coverage prediction interval stress uncertainty"),
                            ("risk", "risk brier logistic probability calibration")):
            yield Source(f"active-{focus}", "Public-profile synthetic evaluation", "Research dashboard",
                         PUBLIC_MANIFEST_DIGEST[:10], evaluation_text(focus, active)), tags


@lru_cache(maxsize=1)
def index():
    entries = []
    topics = {1: "machine learning workflow", 3: "cleaning missing unresolved", 4: "eda exploratory",
              5: "preprocessing features engineering", 6: "data leakage chronological", 7: "regularization coefficients ridge regression r squared",
              8: "precision recall logistic classification calibration", 9: "brier metrics", 10: "prediction intervals uncertainty",
              11: "tuning hyperparameter hyperparameters", 12: "overfitting underfitting generalization synthetic limitations limits real",
              13: "shift drift stress limitations", 14: "importance explainability", 15: "monitor governance"}
    for i, lesson in enumerate(LESSONS, 1):
        text = f"{lesson.guide} {lesson.technical} {lesson.takeaway}"
        entries.append((Source(f"chapter-{i}", LAB, f"{i}. {lesson.title}", digest(text.encode())[:10], text),
                        f"chapter {i} {lesson.title} {topics.get(i, '')}"))
    for path, section, page, tags in DOCS:
        try:
            data = (ROOT / path).read_bytes()
            content = data.decode().split(f"\n## {section}\n", 1)[1].split("\n## ", 1)[0]
        except (OSError, IndexError, UnicodeError):
            continue
        text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", content)
        text = " ".join(text.replace("**", "").split())
        if not INJECTION.search(text):
            entries.append((Source(path + "#" + section, path, section, digest(data)[:10], text[:950], page), tags))
    services = ", ".join(f"{carrier} {service.replace('_', ' ')}" for carrier, service in SERVICE_DAYS)
    entries.extend([
        (Source("planner", "Shipment Planner", "Supported scenarios", "public-profile",
                f"States: {', '.join(LOCATIONS)}. Parcel limits: 4–320 oz, 4–24 inches per side. {services}. "
                "Unsupported lanes can use manual quotes.", "Shipment Planner"), "states supported geography parcel limits"),
        (Source("history", "My Shipments", "Overview and Tracking", "v1",
                "Spend uses recorded payments. Actual transit requires ordered timestamps. Tracking events are "
                "recorded by users. Demo Mode loads fictional Summit Goods history in isolation.", "My Shipments"),
         "my shipments tracking history demo summit goods spending analytics"),
    ])
    try:
        entries.extend(studies())
    except (OSError, ValueError, KeyError, TypeError):
        pass  # Never substitute an unverified report.
    return tuple(entries)


def words(text):
    return set(re.findall(r"[a-z0-9]+", text.lower().replace("120,000", "120000"))) - set(
        "a is how why should who what does about with our i in of to can the for and me my this routewise on do".split())


def retrieve(question, previous="", limit=3):
    """Score only approved sections. Exact chapter references beat incidental word matches."""
    terms = words(question)
    chapter = re.search(r"\bchapter\s+(\d+)\b", question, re.I)
    hits = []
    for source, tags in index():
        if INJECTION.search(source.text):
            continue
        title = words(tags)
        score = 5 * len(terms & title) + len(terms & words(source.text))
        if chapter and source.id == "chapter-" + chapter[1]:
            score += 100
        if previous and len(terms) < 5:
            score += 2 * len(words(previous) & title)
        if score >= 2:
            hits.append((score, source))
    return [entry for _, entry in sorted(hits, key=lambda pair: -pair[0])[:max(0, min(limit, 3))]]
