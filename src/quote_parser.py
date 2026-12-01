"""Parse one copied carrier offer locally, keeping only recognized fields."""

from datetime import date
import re

from src.carrier_quotes import CONDITIONS, ESTIMATE_TYPES, GUARANTEES

CARRIERS = {
    "USPS": r"\b(?:USPS|United States Postal Service)\b",
    "UPS": r"\b(?:UPS|United Parcel Service)\b",
    "FedEx": r"\bFedEx\b",
}
SERVICES = {
    "USPS": ("Priority Mail Express", "Priority Mail", "Ground Advantage", "Media Mail"),
    "UPS": ("Next Day Air Early", "Next Day Air Saver", "Next Day Air", "2nd Day Air A.M.",
            "2nd Day Air", "3 Day Select", "Ground Saver", "Ground"),
    "FedEx": ("First Overnight", "Priority Overnight", "Standard Overnight", "2Day A.M.",
              "2Day", "Express Saver", "Ground Economy", "Home Delivery", "Ground"),
}
LABEL = r"^\s*(?:{labels})\s*:\s*(.*?)\s*$"


def extract_quote(raw):
    """Return editable candidate fields and conflict notices. Never return raw text."""
    text = raw[:6000].replace("\u2013", "-").replace("\u2014", "-").replace("®", "")
    fields, issues = {}, []

    def choose(key, values, label):
        unique = list(dict.fromkeys(values))
        if len(unique) == 1:
            fields[key] = unique[0]
        elif unique:
            issues.append(f"Conflicting {label}. Check the source and enter the correct value.")

    def lines(labels):
        return re.findall(LABEL.format(labels=labels), text, re.IGNORECASE | re.MULTILINE)

    choose("carrier", [name for name, pattern in CARRIERS.items()
                       if re.search(pattern, text, re.IGNORECASE)], "carriers")
    carrier = fields.get("carrier")
    service_lines = lines(r"(?:shipping\s+)?service")
    if carrier:
        services = []
        for line in service_lines or text.splitlines():
            for service in SERVICES[carrier]:
                if re.search(r"\b" + re.escape(service) + r"(?![\w.])", line, re.IGNORECASE):
                    services.append(service)
                    break
        choose("service", services, "services")

    totals = []
    total_lines = lines(r"(?:quoted\s+|shipping\s+|grand\s+|estimated\s+)?total(?:\s+price)?(?:\s*\(USD\))?")
    for line in total_lines:
        match = re.fullmatch(r"(?:USD\s*)?\$?\s*(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d{2}))?\s*(?:USD)?", line, re.I)
        if match:
            totals.append(match[1].replace(",", "") + "." + (match[2] or "00"))
    if len(totals) != len(total_lines):
        issues.append("An explicit total could not be read as USD. Confirm the complete USD total.")
    else:
        choose("total", totals, "USD totals")

    for key, labels in (
        ("ship", r"ship(?:ping)? date|mailing date"),
        ("delivery", r"estimated delivery(?: date)?|expected delivery(?: date)?|delivery date"),
        ("obtained", r"quote date|obtained on"),
    ):
        dates = []
        for value in lines(labels):
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
                try:
                    parsed = date.fromisoformat(value)
                    if not 2000 <= parsed.year <= 2100:
                        raise ValueError
                    dates.append(parsed)
                except ValueError:
                    issues.append(f"Invalid {key} date in pasted quote.")
        choose(key, dates, f"{key} dates")

    windows = []
    for line in lines(r"transit(?: window| time)?|delivery estimate"):
        match = re.fullmatch(r"(\d{1,3})(?:\s*(?:-|to)\s*(\d{1,3}))?\s+(business|calendar) days?", line, re.I)
        if match:
            kind = ESTIMATE_TYPES[3] if match[3].lower() == "business" else ESTIMATE_TYPES[2]
            lower, upper = int(match[1]), int(match[2] or match[1])
            if lower <= upper <= 365:
                windows.append((kind, lower, upper))
                continue
        issues.append("Transit window needs confirmation. Use 0–365 days and specify business or calendar days.")
    if len(set(windows)) > 1 or (windows and "delivery" in fields):
        fields.pop("delivery", None)
        issues.append("Conflicting delivery estimates. Confirm the date or window to use.")
    elif windows:
        fields["estimate_type"], fields["lower"], fields["upper"] = windows[0]
    elif "delivery" in fields:
        fields["estimate_type"] = ESTIMATE_TYPES[1]

    for key, labels in {
        "pricing_tier": r"pricing tier|rate type",
        "tender": r"tender|pickup or drop-off|handoff",
        "destination_type": r"destination type|address type",
        "discounts": r"discounts?", "surcharges": r"surcharges?",
        "cutoff": r"cutoff", "calendar": r"(?:service )?calendar",
    }.items():
        allowed = {value.casefold(): value for value in CONDITIONS[key]}
        choose(key, [allowed[value.casefold()] for value in lines(labels)
                     if value.casefold() in allowed], key.replace("_", " "))

    # Preserve a claim's polarity without retaining surrounding pasted content.
    claims = []
    for value in lines(r"(?:delivery |service )?guarantee"):
        if value.casefold() == "no" or re.search(r"\b(?:not guaranteed|no guarantee|suspended)\b", value, re.I):
            claims.append(GUARANTEES[1])
        elif re.search(r"\b(?:guaranteed|yes|money[- ]back)\b", value, re.I):
            claims.append(GUARANTEES[2])
    choose("guarantee", claims, "guarantee statements")
    fees = lines(r"required fees|fee coverage")
    choose("complete", [value.casefold() == "all included"
                        for value in fees if value.casefold() in ("all included", "not included")], "fee coverage")
    return fields, issues
