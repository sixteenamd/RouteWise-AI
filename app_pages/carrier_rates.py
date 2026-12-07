from datetime import date

import pandas as pd
import streamlit as st

from src.quote_parser import extract_quote
from src.education.prediction import SYNTHETIC_NOTICE, cheapest_details, option_key, price_matches, rank_options, service_name
from src.education.pricing import price_label

from src.carrier_quotes import CARRIER_TOOLS, CONDITIONS, ESTIMATE_TYPES, GUARANTEES, RESTRICTED_TIERS, compare_quotes, create_quote
from src.state import get_saved_quotes, get_saved_shipment, save_quotes, shipment_summary

st.title("Carrier Comparison")
st.caption("U.S. Shipping Planner")
st.info("Live carrier quotes aren’t available yet. Enter quotes you obtained yourself. RouteWise AI does not verify prices, delivery estimates or guarantees.")

carrier_identity = {"USPS": ("#173A6B", "Postal Service"), "UPS": ("#5D3A18", "Parcel delivery"),
                    "FedEx": ("#513381", "Parcel delivery")}
for column, (carrier, url) in zip(st.columns(3), CARRIER_TOOLS.items()):
    color, caption = carrier_identity[carrier]
    with column.container(border=True):
        st.markdown(f"<strong style='color:{color};background:#FFFFFF;padding:.15rem .35rem;"
                    f"border-radius:.25rem;font-size:1.2rem'>{carrier}</strong>",
                    unsafe_allow_html=True)
        st.caption(caption)
        st.link_button(f"{carrier} calculator", url)

shipment = get_saved_shipment()
if shipment is None:
    st.write("Save a shipment before comparing quotes.")
    st.page_link("app_pages/shipment_input.py", label="Open Shipment Planner")
    st.stop()

if st.button("Predict this shipment (synthetic)"):
    st.session_state["education_open"] = True
    st.session_state["education_mode"] = True
    st.switch_page("app_pages/ml_predictions.py")

st.subheader("Shipment summary")
with st.expander("Copy shipment summary", expanded=True):
    st.code(shipment_summary(shipment), language=None)

def reset_editor(values=None, *, edit_index=None, issues=()):
    defaults = {
        "carrier": None, "estimate_type": ESTIMATE_TYPES[0], "service": "", "total": "",
        "ship": shipment["shipping_date"], "obtained": date.today(),
        "guarantee": GUARANTEES[0], "complete": False,
        "qualifications": "", "delivery": None, "lower": None, "upper": None,
        "package_confirmed": False, "pricing_eligible": False,
        **{field: "Unknown" for field in CONDITIONS},
    }
    for field, value in (defaults | (values or {})).items():
        st.session_state[f"quote_{field}"] = value
    st.session_state["quote_paste"] = ""
    st.session_state["quote_edit_index"] = edit_index
    st.session_state["quote_parse_issues"] = issues


def parse_paste():
    fields, issues = extract_quote(st.session_state.get("quote_paste", ""))
    notices = issues or [
        "Review the extracted fields. Fill in any missing conditions shown below."
        if fields else "No supported fields were found. Enter the quote details below."
    ]
    reset_editor({"ship": None, "obtained": None} | fields, issues=notices)


def edit_quote(index, quote):
    reset_editor({
        "carrier": quote.carrier, "estimate_type": quote.estimate_type,
        "service": quote.service, "total": str(quote.total) if quote.total is not None else "",
        "ship": quote.shipping_date, "obtained": quote.obtained, "guarantee": quote.guarantee_status,
        "complete": quote.complete_total, "qualifications": quote.qualifications,
        "delivery": quote.delivery_date, "lower": quote.lower, "upper": quote.upper,
        "package_confirmed": quote.package_confirmed,
        "pricing_eligible": quote.pricing_eligibility_confirmed,
        **{field: getattr(quote, field) for field in CONDITIONS},
    }, edit_index=index)


def change_carrier(previous):
    # Selecting the first carrier can complete pasted details that lack a carrier.
    if previous is not None:
        reset_editor({"carrier": st.session_state["quote_carrier"]},
                     edit_index=st.session_state.get("quote_edit_index"))


def remove_quote(index):
    save_quotes([quote for i, quote in enumerate(get_saved_quotes()) if i != index])
    reset_editor()


result = st.session_state.get("education_result")
if result and result["shipment"] == shipment:
    options = result["options"]
    quotes = get_saved_quotes()
    st.warning(SYNTHETIC_NOTICE)
    descriptions = {
        "Cheapest": "Compare eligible entered quotes or available USPS retail ranges.",
        "Fastest": "Compare clear-weather model durations.",
        "Balanced": "Weigh modeled duration and deadline risk, with comparable prices where available.",
    }
    ranked = {}
    for column, (preference, description) in zip(st.columns(3), descriptions.items()):
        ranked[preference], reason = rank_options(options, quotes, shipment | {"priority": preference}, None)
        winner = next(iter(ranked[preference]), None)
        with column.container(border=True):
            st.markdown(f"**{preference}**")
            st.write(service_name(*option_key(winner)) if winner else "No overall cheapest")
            st.caption(description)
            st.caption(reason)
    if shipment["priority"] == "Cheapest":
        for detail in cheapest_details(options, quotes, shipment):
            st.text(detail)
    matches = price_matches(options, quotes, shipment)
    ranks = {option_key(item): rank for rank, item in enumerate(ranked[shipment["priority"]], 1)}
    st.caption(f"Saved preference · {shipment['priority']}")
    st.table([
        {
            "Rank": str(ranks[option_key(option)]) if option_key(option) in ranks else "—",
            "Modeled service": service_name(*option_key(option)),
            "Clear-weather duration (days)": round(option["normal"]["days"], 1),
            "Synthetic deadline-miss risk": f"{option['normal']['delay_risk']:.1%}",
            "USPS retail estimate": price_label(option.get("retail")),
            "Comparable price (user-entered)": (
                f"${matches[option_key(option)][1]:.2f}" if option_key(option) in matches else "Unknown"
            ),
        } for option in sorted(options, key=lambda item: ranks.get(option_key(item), len(options) + 1))
    ])
else:
    st.caption("Analyze the shipment to see modeled recommendations. Manual comparison is available below.")

with st.expander("Add an Actual Carrier Quote"):
    st.caption("Enter only shipping details. Remove street addresses, account numbers and tracking numbers before pasting.")
    if st.session_state.pop("quote_saved", False):
        # Streamlit only allows writing widget values before rendering or in callbacks.
        reset_editor()
        st.success("User-entered quote saved.")
    quotes = get_saved_quotes()
    edit_index = st.session_state.get("quote_edit_index")
    if len(quotes) < 30 or edit_index is not None:
        st.button("Start new quote", on_click=reset_editor)
        with st.expander("Paste one quote from an official calculator"):
            st.text_area("Quote text", key="quote_paste", max_chars=6000,
                         help="Supported text includes labeled totals, dates, transit windows and pricing conditions.")
            st.button("Extract quote details", on_click=parse_paste)
        for issue in st.session_state.get("quote_parse_issues", []):
            st.info(issue)
        if edit_index is not None:
            st.caption(f"Editing saved quote {edit_index + 1}.")

        previous_carrier = st.session_state.get("quote_carrier")
        carrier = st.selectbox("Carrier and quote source", list(CARRIER_TOOLS), index=None,
                               key="quote_carrier", on_change=change_carrier, args=(previous_carrier,))
        estimate_type = st.selectbox("Delivery estimate type", ESTIMATE_TYPES, key="quote_estimate_type")
        for key, default in (("quote_ship", shipment["shipping_date"]), ("quote_obtained", date.today())):
            if key not in st.session_state:
                st.session_state[key] = default
        with st.form("carrier_quote"):
            service = st.text_input("Shipping service", max_chars=80, key="quote_service")
            total = st.text_input("Quoted total (USD)", placeholder="Leave blank if unavailable", max_chars=20, key="quote_total")
            complete = st.checkbox("Total includes all required fees and surcharges", key="quote_complete")
            ship = st.date_input("Quote shipping date", value=None, min_value=date(2000, 1, 1), max_value=date(2100, 12, 31), key="quote_ship")
            obtained = st.date_input("Quote obtained on", value=None, min_value=date(2000, 1, 1), max_value=date(2100, 12, 31), key="quote_obtained")
            package_confirmed = st.checkbox("Quote covers the saved ZIPs, package and shipping mode", key="quote_package_confirmed")
            guarantee = st.selectbox("Delivery guarantee stated by source", GUARANTEES, key="quote_guarantee")
            qualifications = st.text_area("Guarantee conditions or exclusions (if stated)", max_chars=300, key="quote_qualifications")
            labels = {
                "pricing_tier": "Pricing tier", "tender": "Pickup or drop-off",
                "destination_type": "Destination type", "discounts": "Discounts",
                "surcharges": "Surcharges", "cutoff": "Tender cutoff basis",
                "calendar": "Documented business-day calendar",
            }
            applicable = list(labels)[:5]
            if estimate_type != ESTIMATE_TYPES[0]:
                applicable.append("cutoff")
            if estimate_type == ESTIMATE_TYPES[3]:
                applicable.append("calendar")
            conditions = {
                field: st.selectbox(labels[field], CONDITIONS[field], key=f"quote_{field}")
                for field in applicable
            }
            pricing_eligible = st.checkbox(
                "I qualify for this account or commercial rate (if selected)", key="quote_pricing_eligible",
                help="Confirm the rate is available for this shipment under your own account or commercial terms.",
            )
            delivery = lower = upper = None
            if estimate_type == ESTIMATE_TYPES[1]:
                delivery = st.date_input("Estimated delivery date", value=None, min_value=date(2000, 1, 1), max_value=date(2100, 12, 31), key="quote_delivery")
            elif estimate_type in ESTIMATE_TYPES[2:]:
                lower = st.number_input("Earliest transit days", min_value=0, max_value=365, value=None, key="quote_lower")
                upper = st.number_input("Latest transit days", min_value=0, max_value=365, value=None, key="quote_upper")
            added = st.form_submit_button("Save quote", type="primary")

        if added:
            try:
                quote = create_quote(
                    carrier=carrier, service=service, total_text=total, complete_total=complete,
                    shipping_date=ship, obtained=obtained, guarantee=guarantee,
                    shipment=shipment, package_confirmed=package_confirmed,
                    pricing_eligibility_confirmed=pricing_eligible,
                    qualifications=qualifications, estimate_type=estimate_type,
                    delivery_date=delivery, lower=lower, upper=upper, **conditions,
                )
            except ValueError as error:
                st.error(str(error))
            else:
                quotes = list(quotes)
                if edit_index is None:
                    quotes.append(quote)
                else:
                    quotes[edit_index] = quote
                save_quotes(quotes)
                st.session_state["quote_saved"] = True
                st.rerun()

st.subheader("Saved user-entered quotes")
priority = shipment["priority"]
st.caption(f"Saved preference: {priority}. Ranks apply only within automatically matched shipment and service conditions.")
if priority == "Cheapest":
    st.caption("Lowest complete USD total ranks first.")
elif priority == "Fastest":
    st.caption("Eligible offers need complete totals. Compare like delivery estimate types. Earlier dates or shorter latest transit rank first, then earlier window starts.")
else:
    st.caption("Balanced score = 60% normalized total + 40% normalized latest delivery time. Lower is better. Each measure is scaled from 0 to 1 within its group. Equal values contribute 0.")
if not quotes:
    st.write("No quotes saved. Obtain two comparable quotes to see a ranking.")
    st.stop()

def save_guarantee_filter():
    st.session_state["guaranteed_only"] = st.session_state["quote_only_verified"]


guaranteed = st.checkbox(
    "Only rank verified guarantees", value=st.session_state.get("guaranteed_only", False),
    key="quote_only_verified", on_change=save_guarantee_filter,
)
rows = compare_quotes(quotes, shipment, guaranteed_only=guaranteed)
group_ids = dict.fromkeys(row.group for row in rows if row.group)
group_ids = {group: number for number, group in enumerate(group_ids, 1)}
st.dataframe(pd.DataFrame([
    {
        "Group": str(group_ids[row.group]) if row.group else "—",
        "Rank": str(row.rank) if row.rank is not None else "—",
        "Carrier": row.quote.carrier,
        "Service": row.quote.service,
        "Quoted USD": f"${row.quote.total:.2f}" if row.quote.total is not None else "—",
        "Complete total": "Confirmed by user" if row.quote.complete_total else "Unconfirmed",
        "Delivery estimate": row.quote.delivery_label,
        "Shipping date": row.quote.shipping_date,
        "Guarantee": row.quote.guarantee_status,
        "Pricing tier": row.quote.pricing_tier,
        "Restricted rate eligibility": (
            ("Confirmed by user" if row.quote.pricing_eligibility_confirmed else "Unconfirmed")
            if row.quote.pricing_tier in RESTRICTED_TIERS else "—"
        ),
        "Tender": row.quote.tender,
        "Destination type": row.quote.destination_type,
        "Discounts": row.quote.discounts,
        "Surcharges": row.quote.surcharges,
        "Cutoff": row.quote.cutoff,
        "Service calendar": row.quote.calendar,
        "Qualifications": row.quote.qualifications,
        "Data source": row.quote.provenance.channel,
        "Verification": row.quote.provenance.verification,
        "Recorded at (UTC)": row.quote.provenance.retrieved_at,
        "Calculator reference": row.quote.source,
        "Obtained": row.quote.obtained,
        "Price contribution": f"{row.price_contribution:.3f}" if row.price_contribution is not None else "—",
        "Time contribution": f"{row.delivery_contribution:.3f}" if row.delivery_contribution is not None else "—",
        "Balanced score": f"{row.score:.3f}" if row.score is not None else "—",
        "Unranked reason": row.reason,
    } for row in rows
]), hide_index=True)

selected = st.selectbox("Quote to remove", range(len(quotes)),
                        format_func=lambda i: f"{i + 1}. {quotes[i].carrier} · {quotes[i].service}")
st.button("Edit selected quote", on_click=edit_quote, args=(selected, quotes[selected]))
st.button("Remove selected quote", on_click=remove_quote, args=(selected,))
