"""Bind an explanation to complete local claims rather than a bag of allowed numbers."""
import re

from src.education.assistant_tools import service_line

REFERENCE = re.compile(r"\{\{([a-z_]+\d*)\}\}")
NUMBER = re.compile(r"\d|[%$€£]|\b(?:dollars?|cents|percent)\b", re.I)
UNVERIFIED = re.compile(
    r"\b(?:guarantees?|guaranteed|promises?|will arrive|will be delivered|verified quote|live rate|"
    r"has (?:shipped|arrived|departed|been delivered)|is out for delivery|tracking (?:shows|confirms)|"
    r"confirmed (?:scan|delivery)|real.world accuracy of|(?:costs?|takes?) (?:one|two|three|four|five|six|seven|eight|nine|ten))\b", re.I)
CARRIER = re.compile(r"\b(?:USPS|UPS|FedEx)\b", re.I)
PICK = re.compile(r"\b(?:recommend(?:ed|ation)?|pick|choose|go with|best|fastest|cheapest|lowest|winner|"
                  r"optimal|better (?:option|choice)|use|select|prefer|book)\b", re.I)


def references(facts):
    """Every substitution carries its own subject, units and evidence scope."""
    result = {}
    if "services" in facts:
        first = facts.get("winner")
        reason = facts["reason"]
        if first:
            result["decision"] = f"{first} leads for {facts['priority']}. {reason}"
        else:
            result["decision"] = reason
        for priority, other in facts.get("other_priorities", {}).items():
            result[priority.lower()] = f"{priority}: {other['leader'] or 'no supported winner'}. {other['reason']}"
        prior = facts.get("before")
        if prior:
            result["change"] = (f"Before: {prior['requested']} ({prior['priority']}), {prior['winner'] or 'no winner'}. "
                                f"Now: {facts['requested']} ({facts['priority']}), {first or 'no winner'}.")
            if "unset" not in (prior["requested"], facts["requested"]):
                result["change"] += (f" Services whose windows fit: {len(prior['within_window'])} before, "
                                     f"{len(facts['within_window'])} now.")
        for i, row in enumerate(facts["services"]):
            result[f"service{i}"] = service_line(row)
        if facts.get("gap"):
            result["difference"] = facts["gap"]
    selected = facts.get("selected_scenario")
    if selected:
        low, high = selected["interval_days"]
        result["prediction"] = (f"{facts['duration_model']} for {selected['service']} in {selected['weather']}: "
                                f"{selected['modeled_days']} synthetic days, interval {low}–{high} days. "
                                f"Separate logistic service risk: {selected['modeled_service_deadline_risk']:.1%}.")
    for i, finding in enumerate(facts.get("findings", [])):
        result[f"finding{i}"] = finding
    for key in ("aggregate", "example", "follow_up"):
        if facts.get(key):
            result[key] = facts[key]
    sentences = re.split(r"(?<=\.)\s+", facts.get("evaluation", ""))
    for i, sentence in enumerate(filter(NUMBER.search, sentences)):
        result[f"metric{i}"] = "Synthetic evaluation · " + sentence
    for i, row in enumerate(facts.get("user_entered", [])):
        if row["eligible_entered_usd"] is not None:
            result[f"quote{i}"] = (f"{row['service']} · user-entered USD {row['eligible_entered_usd']:.2f} "
                                   f"· group {row['group']} · rank {row['within_group_rank'] or 'unavailable'}")
    return result


def checked_phrases(phrase, facts):
    """Accept plain-language numbers only with the correct service, evidence type and units."""
    for row in facts.get("services", ()):
        service = re.escape(row["service"])
        expressions = [
            rf"{service} (?:takes|averages|is estimated at) {re.escape(str(row['modeled_days']))} modeled days",
            rf"{service} (?:has an )?educational estimate (?:of |is )?{re.escape(row['educational'])}",
            rf"{service} (?:has a )?modeled window (?:of |is )?{' to '.join(row['arrival'])}",
        ]
        if row["eligible_entered_usd"] is not None:
            amount = re.escape(f"{row['eligible_entered_usd']:.2f}")
            expressions.append(rf"{service} (?:has an )?entered quote (?:of |is )?\${amount}")
        for expression in expressions:
            phrase = re.sub(rf"\b{expression}(?![\d%–-]|\.\d)", "verified detail", phrase, flags=re.I)
    return phrase


def grounded(text, inputs):
    """Resolve references from the current request only. Never let an old price become new evidence."""
    refs, facts = inputs["references"], inputs["facts"]
    if any(key not in refs for key in REFERENCE.findall(text)):
        raise ValueError
    # A card can be correct in isolation and still be used to recommend the wrong service.
    # Keep the decision and its scope together when prose points to a service reference.
    for clause in re.split(r"[\n!?]|(?<=\.)\s", text):
        if PICK.search(clause) and re.search(r"\{\{(?:service|quote)\d+\}\}", clause):
            raise ValueError
    # Exact copies of whole claims are also supported. A figure cannot be reassigned to another service.
    remainder = REFERENCE.sub(" ", text)
    for claim in sorted(refs.values(), key=len, reverse=True):
        remainder = remainder.replace(claim, " ")
    if "{{" in remainder or "}}" in remainder:
        raise ValueError
    if facts.get("tool") == "analytics":
        if "{{aggregate}}" not in text and refs["aggregate"] not in text:
            raise ValueError
        if re.search(r"\b(?:will save|would save|caused by|caused your|always cheaper|is (?:cheaper|superior)|"
                     r"switch to (?:ups|fedex|usps))\b", remainder, re.I):
            raise ValueError
    winner = facts.get("winner")
    complete = "Lowest comparable user-entered price" in facts.get("reason", "")
    if facts.get("priority") == "Cheapest" and not complete:
        winner = None  # A scoped comparison must retain its full limitation through the decision reference.
    for phrase in re.split(r"[\n!?]|(?<=\.)\s", remainder):
        plain = phrase.replace("*", "")
        if CARRIER.search(plain) and PICK.search(plain):
            if (not winner or winner.lower() not in plain.lower() or len(CARRIER.findall(plain)) != 1
                    or (re.search(r"\b(?:cheapest|least expensive|lowest)\b", plain, re.I) and not complete)
                    or re.search(r"\bfastest\b", plain, re.I) and facts.get("priority") != "Fastest"):
                raise ValueError
        plain = checked_phrases(plain, facts)
        for row in facts.get("services", []):
            plain = plain.replace(row["service"], "service")
        plain = re.sub(r"\b(?:not|no|never|cannot|isn’t|isn't) (?:a |an )?(?:delivery )?guarantee(?:d|s)?\b",
                       "", plain, flags=re.I)
        plain = re.sub(r"\b(?:avoid|without|cannot offer|cannot make|does not|do not|never) (?:a )?guarantees?\b",
                       "", plain, flags=re.I)
        if NUMBER.search(plain) or UNVERIFIED.search(plain):
            raise ValueError
    return REFERENCE.sub(lambda match: refs[match[1]], text)
