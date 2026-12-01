"""Local, approved shipping guidance used before any external assistant is enabled."""


import re


def guide(question, prior_topic, shipment, historical):
    words = set(re.findall(r"[a-z]+", question.lower()))
    if any(word in words for word in ("cost", "price", "prices", "rate", "rates", "quote", "quotes", "cheap", "cheapest", "guarantee")):
        topic = "rates"
    elif any(word in words for word in ("model", "olist", "historic", "historical", "prediction", "accuracy", "accurate")):
        topic = "research"
    elif any(word in words for word in ("ship", "shipping", "preference", "fast", "fastest", "balanced", "package")):
        topic = "shipment"
    else:
        topic = prior_topic or "help"

    if topic == "rates":
        answer = "Live USPS, UPS and FedEx rates and service commitments are unavailable here. Check carrier tools for current pricing and deadlines."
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
