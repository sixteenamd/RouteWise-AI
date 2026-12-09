"""Shared presentation for the delivery dashboard and the carrier page."""

from datetime import date
from html import escape

import streamlit as st

from src.education.deadline import LIKELY, METHOD, UNCERTAIN, UNKNOWN, UNLIKELY, assess_deadline, deadline_note
from src.education.prediction import (
    cheapest_details, closest_deadline_options, deadline_candidates, estimated_balanced, option_key,
    price_matches, rank_options, service_name,
)
from src.education.pricing import ZONE_TOOL, estimate_evidence, option_estimate, price_label
from src.state import get_saved_shipment, save_shipment
from src.validation import SHIPPING_PRIORITIES

CARRIERS = {"USPS": "USPS", "UPS": "UPS", "FEDEX": "FedEx"}
OUTLOOK_HEADINGS = {
    "Cheapest": "Shipping Cost Outlook",
    "Fastest": "Delivery Time Outlook",
    "Balanced": "Cost & Delivery Outlook",
}
DEADLINE_KPI = {LIKELY: "Likely", UNCERTAIN: "Uncertain", UNLIKELY: "Unlikely", UNKNOWN: "Unknown"}


def service_text(option):
    return service_name(*option_key(option))


def arrival_label(window):
    start, end = map(date.fromisoformat, window)
    if (start.year, start.month) == (end.year, end.month):
        return f"{start:%b} {start.day}–{end.day}, {start.year}"
    return f"{start:%b} {start.day}, {start.year} – {end:%b} {end.day}, {end.year}"


def update_preference(key, field):
    previous = get_saved_shipment()
    value = st.session_state[key]
    if field == "deliver_by" and value and value < previous["shipping_date"]:
        st.session_state["rw_invalid_deadline"] = True
        return
    shipment = previous | {field: value}
    save_shipment(shipment)
    result = st.session_state.get("education_result")
    if result and result["shipment"] == previous:
        result["shipment"] = get_saved_shipment().copy()


def render_preference(shipment, page):
    key = f"rw_priority_{page}"
    # Refresh the widget from the saved shipment when returning from the other comparison page.
    st.session_state[key] = shipment["priority"]
    st.radio("Compare by", SHIPPING_PRIORITIES, horizontal=True, key=key,
             on_change=update_preference, args=(key, "priority"))


def render_deadline(shipment, page):
    key = f"rw_delivery_deadline_{page}"
    st.session_state[key] = shipment.get("deliver_by")
    st.date_input("Deliver by", key=key, on_change=update_preference, args=(key, "deliver_by"),
                  help="Optional. End of the requested day in the destination’s local time.")
    if st.session_state.pop("rw_invalid_deadline", False):
        st.error("Deliver by cannot be earlier than the shipping date.")
    if requested := shipment.get("deliver_by"):
        days = (requested - shipment["shipping_date"]).days
        st.caption("Same-day request. Modeled windows may extend later."
                   if days == 0 else f"{days} calendar days from shipping date to requested date.")


def price_for(option, prices):
    entered = prices.get(option_key(option))
    if entered:
        return f"${entered[1]:.2f}", "Eligible entered quote"
    estimate = option_estimate(option)
    if estimate:
        center = estimate.get("central_cents")
        if center is not None and estimate["low_cents"] != estimate["high_cents"]:
            return f"About ${round(center / 100):,}", estimate["kind"]
        return price_label(estimate), estimate["kind"]
    return "Unavailable", "Price unavailable for these inputs"


def range_detail(option, prices):
    estimate = option_estimate(option)
    if estimate and option_key(option) not in prices and estimate["low_cents"] != estimate["high_cents"]:
        return f'<div class="rw-carrier-detail">Plausible range {escape(price_label(estimate))}</div>'
    return ""


def decision_hero(result, winner, reason, prices):
    shipment = result["shipment"]
    priority = shipment["priority"]
    label = "Estimated recommendation"
    if not winner:
        label = "Pricing by source"
    elif priority == "Cheapest":
        label = "Entered quote comparison" if option_key(winner) in prices else "Estimated recommendation · USPS retail comparison"
    wanted = shipment.get("deliver_by")
    if winner:
        title = service_text(winner)
    elif wanted and reason.startswith("No modeled service"):
        label, title = "Deadline assessment", "No likely match"
    else:
        title = "No overall cheapest"
    origin = escape(f"{shipment['origin_zip']} · {result['origin']}")
    destination = escape(f"{shipment['destination_zip']} · {result['destination']}")
    mode = escape(shipment["mode"])
    scheduled = f"{mode} · {shipment['weight']:g} lb · Ships {shipment['shipping_date']:%b %d}"
    arrival = f"Illustrative arrival · {arrival_label(winner['window'])}" if winner else "Use the carrier cards to compare available services."
    st.markdown(
        f"""<section class="rw-decision" aria-label="Shipment recommendation">
        <div class="rw-route"><span><small>Origin</small><strong>{origin}</strong></span>
        <i aria-hidden="true"></i><span><small>Destination</small><strong>{destination}</strong></span></div>
        <span class="rw-scope">{escape(priority)} · {escape(label)}</span>
        <h2>{escape(title)}</h2><p>{escape(reason)}</p>
        <p class="rw-meta">{escape(scheduled)} &nbsp; · &nbsp; {escape(arrival)}</p></section>""",
        unsafe_allow_html=True,
    )
    case = winner["normal"] if winner else None
    cost, evidence = price_for(winner, prices) if winner else ("See prices by source", None)
    if evidence:
        st.caption(evidence)
    stats = (
        ("Estimated shipping cost", cost, evidence),
        ("Estimated delivery time", f"{case['days']:.1f} days" if case else "Choose a service", "Clear-weather simulation"),
        ("Modeled delay risk", f"{case['delay_risk']:.1%}" if case else "Choose a service", "Synthetic deadline-miss probability"),
        ("Recommended service", title, priority),
    )
    if wanted:
        feasibility = assess_deadline(winner.get("window"), wanted)[0] if winner else None
        stats = (
            ("Estimated shipping cost", cost if winner else "See prices", evidence),
            ("Estimated arrival", arrival_label(winner["window"]) if winner else "See windows",
             "Clear-weather simulation"),
            ("Requested delivery date", f"{wanted:%b %d, %Y}", "End of the day at the destination"),
            ("Deadline feasibility", DEADLINE_KPI[feasibility] if winner else "See services", METHOD),
        )
    with st.container(key="rw_primary_metrics"):
        for column, (caption, value, help_text) in zip(st.columns(4), stats):
            column.metric(caption, value, border=True, help=help_text)


def choose_option(option):
    st.session_state["rw_explored_service"] = option_key(option)


def outlook_insight(priority, winner, reason, prices):
    if winner is None:
        if reason.startswith("No modeled service"):
            return "No likely deadline match"
        return "No overall cheapest established" if priority == "Cheapest" else "Recommendation unavailable"
    name = service_text(winner)
    if priority == "Cheapest":
        if option_key(winner) not in prices:
            return f"{name} leads within USPS retail postage"
        return f"{name} has the lowest comparable entered price"
    return name


def outlook_price_table(options, prices):
    rows = []
    for option in sorted(options, key=lambda item: tuple(CARRIERS).index(item["carrier"])):
        carrier, service = option_key(option)
        name = service_name(carrier, service).removeprefix(CARRIERS[carrier] + " ")
        entered = prices.get((carrier, service))
        estimate = option_estimate(option)
        if entered:
            amount, evidence = f"${entered[1]:.2f}", "Eligible user-entered quote"
        else:
            amount = price_label(estimate)
            evidence = estimate["kind"] if estimate else "No price evidence for this shipment"
        rows.append(
            f'<tr><td><span class="rw-carrier-mark {carrier.lower()}">{CARRIERS[carrier]}</span></td>'
            f'<th scope="row">{escape(name)}<small>{escape(evidence)}</small></th>'
            f'<td class="rw-outlook-amount">{escape(amount)}</td></tr>'
        )
    return ('<table class="rw-outlook-prices" aria-label="Prices by carrier service">'
            '<thead><tr><th scope="col">Carrier</th><th scope="col">Service</th>'
            '<th scope="col">Price (USD)</th></tr></thead><tbody>' + "".join(rows) + "</tbody></table>")


def render_pricing_methodology(options, quotes, shipment, speed):
    with st.expander("Pricing sources & methodology"):
        st.write("Prices assume standard rectangular U.S. parcels and drop-off. Confirm carrier eligibility and "
                 "any applicable charges. Personal or Business mode does not establish address type or account rates.")
        st.write("Entered quotes require confirmed package match, pricing eligibility, and complete applicable fees. "
                 "Compare eligible quotes within matching pickup, drop-off, and destination conditions. "
                 "Published and historical prices can differ in dates, coverage, fees, or other assumptions. "
                 "Overlapping ranges and unresolved charges can prevent an overall price comparison.")
        st.markdown(f"[Official USPS zone information]({ZONE_TOOL})")
        if shipment["priority"] == "Cheapest":
            for detail in cheapest_details(options, quotes, shipment, speed):
                st.markdown(f"<p>{escape(detail)}</p>", unsafe_allow_html=True)
        for option in options:
            estimate = option_estimate(option)
            if not estimate:
                continue
            st.markdown(f"**{service_text(option)}** · {price_label(estimate)} · {estimate_evidence(estimate)}")
            if estimate.get("pricing_date"):
                dimensional = estimate["dimensional_weight_lb"]
                weight = f"{dimensional} lb" if dimensional is not None else "not applied"
                st.caption(f"{estimate['method']} · Actual weight {estimate['actual_weight_lb']:g} lb · "
                           f"DIM weight {weight} · Pricing for {estimate['pricing_date']}")
            st.write(f"{estimate['included']}. {estimate['excluded']}.")
            if estimate.get("zone_checked_on"):
                st.caption(f"Zone evidence checked {estimate['zone_checked_on']}.")
            links = [f"[Carrier publication · Source dated {estimate['revision']}]({estimate['source']})"]
            if estimate.get("zone_source"):
                links.append(f"[Zone reference]({estimate['zone_source']})")
            st.markdown(" · ".join(links))


def render_comparison_outlook(result, quotes, prices, winner, reason):
    shipment, options = result["shipment"], result["options"]
    priority = shipment["priority"]
    wanted = shipment.get("deliver_by")
    with st.container(border=True, key="rw_comparison_outlook"):
        st.markdown(
            f'<div class="rw-outlook"><h3>{escape(OUTLOOK_HEADINGS[priority])}</h3>'
            f'<p class="rw-outlook-insight">{escape(outlook_insight(priority, winner, reason, prices))}</p>'
            f'<p class="rw-outlook-reason">{escape(reason)}</p></div>',
            unsafe_allow_html=True,
        )
        if priority == "Cheapest":
            if wanted:
                st.caption("All six services are shown. The recommendation accounts for the requested date.")
            st.markdown(outlook_price_table(options, prices), unsafe_allow_html=True)
            if any(option_estimate(item) for item in options):
                st.caption("Educational retail estimates and historical ranges depend on source terms and fees. "
                           "Confirm the total with the carrier before shipping.")
            if quotes:
                st.caption("Entered totals are shown when eligible and matched to a modeled service. "
                           "See methodology for quote groups and conditions.")
        elif winner:
            case = winner.get("normal") or {}
            arrival = (f"Illustrative arrival {arrival_label(winner['window'])}"
                       if winner.get("window") else "Illustrative arrival unavailable")
            evidence = [arrival]
            if case.get("days") is not None:
                evidence.insert(0, f"{case['days']:.1f} modeled days")
            if priority == "Balanced" and case.get("delay_risk") is not None:
                evidence.append(f"{case['delay_risk']:.1%} modeled delay risk")
            st.caption(" · ".join(evidence))

        if priority == "Balanced" and not prices:
            scope = deadline_candidates(options, quotes, shipment)[0] if wanted else options
            comparison = estimated_balanced(scope)
            if comparison:
                compatible, price_sensitive = comparison
                if "Balances comparable published USPS estimates" not in reason:
                    st.markdown(f"**USPS retail postage only** · {service_text(compatible[0])}. "
                                "50% cost, 30% modeled delivery time, 20% modeled risk.")
                if price_sensitive:
                    st.caption("Price-sensitive: the leading USPS option can change across the plausible prices.")
                else:
                    st.caption("The leading USPS option stays the same across these modeled price bounds.")

        render_pricing_methodology(options, quotes, shipment, result["speed"])


def render_carriers(result, ranked, prices, winner, page, *, interactive=True):
    options = result["options"]
    shipment = result["shipment"]
    wanted = shipment.get("deliver_by")
    ordering = ranked or (closest_deadline_options(options, wanted) if wanted else [])
    ranks = {option_key(option): place for place, option in enumerate(ordering, 1)}
    by_carrier = {carrier: sorted(
        (item for item in options if item["carrier"] == carrier),
        key=lambda item: (ranks.get(option_key(item), 99), item["normal"]["days"]),
    ) for carrier in CARRIERS}
    by_carrier = {carrier: services for carrier, services in by_carrier.items() if services}
    st.subheader("Compare carriers")
    order = sorted(by_carrier, key=lambda carrier: ranks.get(option_key(by_carrier[carrier][0]), 99))
    # Default to the recommendation. An explicit selection is shared across comparison pages.
    selected_key = st.session_state.get("rw_explored_service")
    default = winner or (ordering[0] if ordering else min(options, key=lambda item: item["normal"]["days"]))
    selected = next((item for item in options if option_key(item) == selected_key), default)
    for column, carrier in zip(st.columns(len(order)), order):
        active = selected["carrier"] == carrier
        shown = selected if active else by_carrier[carrier][0]
        cost, evidence = price_for(shown, prices)
        case = shown["normal"]
        why = (
            "Shortest modeled delivery time" if shown is winner and shipment["priority"] == "Fastest"
            else "Top option under the Balanced preference" if shown is winner and shipment["priority"] == "Balanced"
            else "Cost comparison within this price source" if shown is winner
            else "Entered price for this shipment" if option_key(shown) in prices
            else "Published range for standard parcels" if shown.get("retail")
            else "Check the range and any additional charges" if shown.get("price_estimate")
            else "Compare modeled time and risk; price is missing"
        )
        with column.container(border=True, key=f"rw_carrier_{'active_' if active else ''}{page}_{carrier}"):
            st.markdown(
                f'<span class="rw-carrier-mark {carrier.lower()}">{CARRIERS[carrier]}</span>'
                f'<div class="rw-carrier-service">{escape(service_text(shown))}</div>'
                f'<div class="rw-carrier-value"><strong>{escape(cost)}</strong></div>'
                f'<div class="rw-carrier-detail">{escape(evidence)}</div>'
                f'{range_detail(shown, prices)}'
                f'<div class="rw-carrier-value">{case["days"]:.1f} days · {case["delay_risk"]:.1%} modeled risk</div>',
                unsafe_allow_html=True,
            )
            st.caption(why)
            if wanted:
                st.write(deadline_note(shown, shipment))
            if interactive:
                st.button(f"{'Selected' if active else 'Explore'} {CARRIERS[carrier]}",
                          key=f"rw_{page}_{carrier}", disabled=active,
                          on_click=choose_option, args=(shown,), icon=":material/check:" if active else None)

    if interactive:
        services = by_carrier[selected["carrier"]]
        with st.container(border=True, key=f"rw_explore_{page}"):
            st.write(f"**Explore {CARRIERS[selected['carrier']]} services**")
            key = f"rw_service_{page}_{selected['carrier']}"
            choices = {option_key(item): item for item in services}
            st.session_state[key] = option_key(selected)

            def update_service():
                st.session_state["rw_explored_service"] = st.session_state[key]

            choice = st.radio("Service to explore", list(choices), horizontal=True, key=key,
                              format_func=lambda name: service_text(choices[name]), on_change=update_service)
            selected = choices[choice]
            cost, evidence = price_for(selected, prices)
            st.caption(f"{service_text(selected)} · {cost} ({evidence}) · "
                       f"Illustrative arrival {arrival_label(selected['window'])}")
            if wanted:
                st.caption(f"Customer deadline {wanted:%b %d, %Y} · {deadline_note(selected, shipment)}")
            estimate = option_estimate(selected)
            if estimate:
                with st.expander("Price evidence and fees"):
                    st.write(estimate_evidence(estimate))
                    if estimate.get("central_cents") is not None:
                        st.write(f"{price_label(estimate)} · {estimate['method']}")
                        dimensional = estimate.get("dimensional_weight_lb")
                        st.caption(f"Actual weight {estimate['actual_weight_lb']:g} lb · "
                                   f"DIM weight {f'{dimensional} lb' if dimensional is not None else 'not applied'} · "
                                   f"Pricing for {estimate['pricing_date']}")
                        st.markdown(f"[Zone reference]({estimate['zone_source']})")
                    st.write(f"{estimate['included']}. {estimate['excluded']}.")
                    st.markdown(f"Source dated {estimate['revision']} · [Carrier publication]({estimate['source']})")
    return selected


def services_table(options, ranked, prices, shipment=None):
    ranks = {option_key(option): place for place, option in enumerate(ranked, 1)}
    wanted = (shipment or {}).get("deliver_by")
    ordered = sorted(options, key=lambda item: ranks.get(option_key(item), len(options) + 1))
    if wanted and not ranked:
        ordered = closest_deadline_options(options, wanted)
    return [
        {
            "Rank": str(ranks[option_key(option)]) if option_key(option) in ranks else "—",
            "Modeled service": service_text(option),
            "Clear-weather duration (days)": round(option["normal"]["days"], 1),
            "Synthetic deadline-miss risk": f"{option['normal']['delay_risk']:.1%}",
            "Educational price": price_label(option_estimate(option)),
            "Price evidence": option_estimate(option)["kind"] if option_estimate(option) else "Unavailable",
            "Comparable price (user-entered)": (
                f"${prices[option_key(option)][1]:.2f}" if option_key(option) in prices else "Unknown"
            ),
        } | ({
            "Illustrative arrival": arrival_label(option["window"]),
            "Customer deadline": deadline_note(option, shipment),
        } if wanted else {}) for option in ordered
    ]


def compare(result, quotes):
    shipment, options = result["shipment"], result["options"]
    ranked, reason = rank_options(options, quotes, shipment, result["speed"])
    return ranked, reason, price_matches(options, quotes, shipment)
