"""Session-only parcel details and read-only use of the reviewed dashboard workflow."""
import re
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta

from skops.io.exceptions import UntrustedTypesFoundException

from src.education import assistant as local
from src.education.geography import resolve_state, states_for
from src.education.prediction import (
    closest_deadline_options, evaluate_shipment, option_key, recommendation,
)
from src.us_simulation.lab import load_public_simulation
from src.us_simulation.simulator import LOCATIONS
from src.validation import validate_shipment

EARLIER = re.compile(r"\b(one|two|three|four|five|six|seven|\d{1,2}) days? (earlier|sooner|later)\b", re.I)
DATE = r"(?:\d{4}-\d\d?-\d\d?|\d\d?/\d\d?/\d{4}|today|tomorrow)"
LANE = re.compile(r"\b(\d{5})\s*(?:to|→|->|–)\s*(\d{5})\b", re.I)
MEASURE = r"(\d{1,4}(?:\.\d+)?)"
SEPARATOR = r'\s*(?:in(?:ches)?|")?\s*[x×*]\s*'
DIMENSIONS = re.compile(r"(?<![\d.-])" + SEPARATOR.join([MEASURE] * 3) + r"(?![\d]|\s*(?:cm|mm|ft)\b)", re.I)
WEIGHT = re.compile(r"(?<![\d.-])" + MEASURE + r"\s*(lb|pound|oz|ounce)s?\b", re.I)
NEEDED = dict(origin_zip="origin ZIP", destination_zip="destination ZIP", weight="weight in lb",
              length="dimensions in inches (L x W x H)", shipping_date="ship date (YYYY-MM-DD)")


@dataclass
class Scenario:
    fields: dict = field(default_factory=dict)
    confirmations: dict = field(default_factory=dict)
    pending: str = ""
    offset: int | None = None
    priority: str = ""
    weather: str = ""
    detached: bool = False

    def parcel(self, saved):
        return {**({} if self.detached else saved or {}), **self.fields}


def parse_day(value):
    if value in ("today", "tomorrow"):
        return date.today() + timedelta(days=int(value == "tomorrow"))
    return datetime.strptime(value, "%m/%d/%Y" if "/" in value else "%Y-%m-%d").date()


def preference(text):
    if re.search(r"\b(?:money|price|cost|budget) (?:(?:is|were|was) (?:not |no |n['’]t )(?:a |an )?"
                 r"(?:concern|object|factor|issue)|(?:does|did)(?:n['’]t| not) matter)|"
                 r"\b(?:ignore (?:price|cost)|regardless of (?:price|cost)|speed first|asap|fastest|faster)\b", text):
        return "Fastest"
    if re.search(r"\b(?:cheapest|lowest (?:cost|price)|save money|reduce (?:my )?shipping costs?)\b", text):
        return "Cheapest"
    if re.search(r"\bbalanced?\b", text):
        return "Balanced"
    return ""


def read_details(text, saved, previous):
    """Accept labeled fields or a compact parcel description. Never use planner defaults."""
    fields = {}
    if lane := LANE.search(text):
        fields.update(origin_zip=lane[1], destination_zip=lane[2])
    for key, prefix in (("origin_zip", "origin|from"), ("destination_zip", "destination|to")):
        match = re.search(rf"\b(?:{prefix})\s*(?:zip)?\s*[:=]?\s*(\d{{5}})\b", text)
        if match:
            fields[key] = match[1]
    if dims := DIMENSIONS.search(text):
        fields.update(zip(("length", "width", "height"), map(float, dims.groups())))
    reduction = re.search(r"\b(?:reduc\w*|cut|lower\w*|lighten\w*)[^.?!]{0,48}\bby (one|two|three|four|five|six|seven|\d+(?:\.\d+)?)\s*(?:pounds?|lbs?)\b", text)
    if reduction:
        original = previous.parcel(saved).get("weight")
        amount = local.RELATIVE_DAYS.get(reduction[1]) or float(reduction[1])
        if original is None or original <= amount:
            raise ArithmeticError
        fields["weight"] = original - amount
    elif weight := WEIGHT.search(text):
        fields["weight"] = float(weight[1]) / (16 if weight[2] in ("oz", "ounce") else 1)
    for key, prefix in (("shipping_date", "ship(?:ping|s)?|send|dispatch|drop off"),
                        ("deliver_by", "deadline|deliver(?:y)?|due|by|need it|original")):
        match = re.search(rf"\b(?:{prefix})\s*(?:date)?\s*(?:is|on|by|was|:|=)?\s*({DATE})\b", text)
        if match:
            fields[key] = parse_day(match[1])
    if previous.pending and re.fullmatch(DATE, text.strip(" .")):
        known = previous.parcel(saved)
        deadline_needed = previous.offset is not None or previous.pending == "customer_deadline"
        key = "deliver_by" if deadline_needed and not known.get("deliver_by") else "shipping_date"
        fields[key] = parse_day(text.strip(" ."))
    if re.search(r"\b(?:personal|business)\b", text) and (fields or previous.pending):
        fields["mode"] = "Business" if "business" in text else "Personal"
    parcel = previous.parcel(saved) | fields
    confirmations = previous.confirmations.copy()
    for side in ("origin", "destination"):
        match = re.search(rf"\b{side} state\s*(?:is|:|=)?\s*([a-z]{{2}})\b", text)
        if match and parcel.get(side + "_zip"):
            confirmations[parcel[side + "_zip"]] = match[1].upper()
    return replace(previous, fields=previous.fields | fields, confirmations=confirmations)


def prepare_turn(question, topic, previous, saved):
    """Resolve a pending clarification, retaining only typed parcel fields across turns."""
    text = question.lower().strip()
    if re.search(r"\b(?:original shipment|reset scenario|back to (?:my |the )?(?:saved|dashboard))\b", text):
        return Scenario(), "recommendation"
    if re.search(r"\b(?:new|different) (?:shipment|parcel|package)\b", text):
        previous = Scenario(detached=True)
        topic = "recommendation"
    current = read_details(text, saved, previous)
    changed = current.fields != previous.fields or current.confirmations != previous.confirmations
    priority = preference(text)
    if changed or (previous.pending and priority):
        topic = previous.pending or "recommendation"
    if priority and topic in ("customer_deadline", "recommendation", "general"):
        current.priority = priority
        if topic == "general":
            topic = "recommendation"
    if earlier := EARLIER.search(text):
        count = int(earlier[1]) if earlier[1].isdigit() else local.RELATIVE_DAYS[earlier[1]]
        current.offset = count if earlier[2] == "later" else -count
        topic = "customer_deadline"
    if topic in ("weather_scenario", "snow"):
        current.weather = local.weather_scenario(text) or "Severe regional disruption"
    return current, topic


def missing_details(parcel, topic, offset):
    missing = [label for key, label in NEEDED.items() if key not in parcel]
    if (offset is not None or topic == "customer_deadline") and not parcel.get("deliver_by"):
        missing.insert(0, "original delivery deadline (YYYY-MM-DD)")
    return missing


def prediction(parcel, cached, confirmations, quotes, loader=load_public_simulation):
    """Use the same bundle, geography, proxy calendars and default service as the dashboard."""
    errors = validate_shipment(parcel)
    if errors:
        return None, errors[0] + " Please correct it here."
    states = []
    for side in ("origin", "destination"):
        code = parcel[side + "_zip"]
        choices = states_for(code)
        confirmed = confirmations.get(code)
        if confirmed and choices and confirmed not in choices:
            return None, f"The {side} state conflicts with its ZIP. Please correct the ZIP or {side} state."
        state = resolve_state(code, confirmed)
        if not state:
            return None, f"I can’t resolve that ZIP. Please give the {side} state as a two-letter code."
        if state not in LOCATIONS:
            return None, f"The {side} state is outside model coverage. Compare current carrier quotes for this lane."
        states.append(state)
    origin, destination = states
    if (cached and cached.get("shipment") == parcel and cached.get("origin") == origin
            and cached.get("destination") == destination and cached.get("selected")):
        return cached, ""
    try:
        models, _ = loader()
        options = evaluate_shipment(models, parcel, origin, destination)
    except (OSError, ValueError, KeyError, OverflowError, UntrustedTypesFoundException):
        return None, ("I couldn’t calculate a verified result. Check model availability and coverage "
                      "(4–320 oz and 4–24 inches per side). Use comparable carrier quotes in the meantime.")
    winner, _ = recommendation(options, quotes, parcel, None)
    if not winner:
        wanted = parcel.get("deliver_by")
        winner = closest_deadline_options(options, wanted)[0] if wanted else min(options, key=lambda o: o["normal"]["days"])
    return dict(shipment=parcel.copy(), origin=origin, destination=destination, options=options,
                selected=option_key(winner), weather="Clear", speed=None), ""
