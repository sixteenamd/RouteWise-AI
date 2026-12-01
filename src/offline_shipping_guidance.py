"""Local shipping guidance grounded in session data and published research scope."""

import re

from src.carrier_quotes import compare_quotes

RATE_WORDS = {
    "cost", "price", "prices", "rate", "rates", "quote", "quotes", "cheap", "cheapest",
    "guarantee", "compare", "comparison", "faster", "fastest",
}
RESEARCH_WORDS = {"model", "olist", "amazon", "historic", "historical", "prediction", "accuracy", "accurate"}
SHIPMENT_WORDS = {"ship", "shipping", "preference", "fast", "balanced", "package"}


def explain_comparison(shipment, quotes, guaranteed_only=False):
    if not shipment or not quotes:
        return "No user-entered quotes are saved. Add quotes from the official calculators to compare them."
    priority = shipment["priority"]
    rows = compare_quotes(quotes, shipment, guaranteed_only=guaranteed_only)
    leaders = [row for row in rows if row.rank == 1]
    answer = f"Your saved preference is {priority}. These are user-entered estimates. Live rates and guarantees are unavailable here."
    rules = {
        "Cheapest": "Complete USD totals rank from lowest to highest.",
        "Fastest": "Earlier delivery dates or shorter latest transit windows rank first within the same estimate type.",
        "Balanced": "Lower scores rank first using 60% normalized total and 40% normalized latest delivery time.",
    }
    answer += " " + rules[priority]
    if guaranteed_only:
        answer += " Guaranteed-only ranking requires verified applicability."
    reasons = sorted({row.reason for row in rows if row.reason})
    if not leaders:
        return answer + " No comparable pair. " + "; ".join(reasons) + "."

    groups = list(dict.fromkeys(row.group for row in leaders))
    if len(groups) > 1:
        answer += " There is no overall winner across groups with differing terms or estimate types."
    for number, group in enumerate(groups, 1):
        names = []
        for row in leaders:
            if row.group == group:
                quote = row.quote
                price = f", entered total USD {quote.total:.2f}" if quote.total is not None else ""
                detail = f"{quote.carrier} {quote.service}{price}, delivery estimate: {quote.delivery_label}, guarantee: {quote.guarantee_status}"
                if row.score is not None:
                    detail += f", price contribution {row.price_contribution:.3f} + delivery contribution {row.delivery_contribution:.3f} = {row.score:.3f}"
                names.append(detail)
        leader_label = "tied for first" if len(names) > 1 else "ranked first"
        answer += f" Within ranked group {number}, {leader_label}: " + "; ".join(names) + "."
    unranked = sum(row.rank is None for row in rows)
    if unranked:
        answer += f" {unranked} quote(s) were unranked. Reasons: " + "; ".join(reasons) + "."
    return answer


def guide(question, prior_topic, shipment, historical, quotes=(), guaranteed_only=False):
    words = set(re.findall(r"[a-z]+", question.lower()))
    if words & RESEARCH_WORDS:
        topic = "research"
    elif words & RATE_WORDS:
        topic = "rates"
    elif words & SHIPMENT_WORDS:
        topic = "shipment"
    else:
        topic = prior_topic or "help"

    if topic == "rates":
        answer = "Live USPS, UPS and FedEx rates and service commitments are unavailable here. "
        answer += explain_comparison(shipment, quotes, guaranteed_only)
    elif topic == "research":
        answer = "Olist estimates describe historical Brazilian marketplace orders. U.S. routing research compares multi-stop sequences and cannot estimate your parcel's arrival."
        if historical:
            answer += f" Your historical Olist example estimated {historical['days']:.2f} days."
    elif topic == "shipment":
        answer = "Compare carriers using the package's packed dimensions and weight, destination, and delivery deadline."
        if shipment:
            answer += f" Your saved preference is {shipment['priority']}."
    else:
        answer = "Ask about carrier availability, shipment preferences, or the historical models."
    return topic, answer
