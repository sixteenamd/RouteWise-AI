from datetime import date

import pandas as pd
import streamlit as st

from src.carrier_quotes import CARRIER_TOOLS, ESTIMATE_TYPES, GUARANTEES, compare_quotes, create_quote
from src.state import get_saved_quotes, get_saved_shipment, save_quotes, shipment_summary

st.title("Carrier Rate Comparison")
st.caption("U.S. Shipping Planner")
st.info("Live carrier quotes aren’t available yet. Enter quotes you obtained yourself. RouteWise AI does not verify prices, delivery estimates or guarantees.")

for column, (carrier, url) in zip(st.columns(3), CARRIER_TOOLS.items()):
    column.link_button(f"{carrier} calculator", url)

shipment = get_saved_shipment()
if shipment is None:
    st.write("Save a shipment before comparing quotes.")
    st.page_link("app_pages/shipment_input.py", label="Open Shipment Input")
    st.stop()

st.subheader("Shipment summary")
with st.expander("Copy shipment summary", expanded=True):
    st.code(shipment_summary(shipment), language=None)

st.subheader("Add a user-entered quote")
st.caption("Copy the total and conditions from the official calculator. Keep notes free of addresses, account numbers and other personal information.")
quotes = get_saved_quotes()
if len(quotes) < 30:
    carrier = st.selectbox("Carrier and quote source", list(CARRIER_TOOLS))
    estimate_type = st.selectbox("Delivery estimate type", ESTIMATE_TYPES)
    with st.form("carrier_quote"):
        service = st.text_input("Shipping service", max_chars=80)
        total = st.text_input("Quoted total (USD)", placeholder="Leave blank if unavailable", max_chars=20)
        complete = st.checkbox("Total includes all required fees and surcharges")
        ship = st.date_input("Quote shipping date", shipment["shipping_date"])
        obtained = st.date_input("Quote obtained on", date.today(), max_value=date.today())
        guarantee = st.selectbox("Delivery guarantee listed by source", GUARANTEES)
        terms = st.text_input(
            "Comparison group", max_chars=60,
            help="Use the same label only for matching conditions such as drop-off or pickup, add-ons and discounts. Leave blank to keep the quote unranked.",
        )
        qualifications = st.text_area("Service qualifications", max_chars=300)
        delivery = lower = upper = None
        if estimate_type == ESTIMATE_TYPES[1]:
            delivery = st.date_input("Estimated delivery date", value=None)
        elif estimate_type in ESTIMATE_TYPES[2:]:
            lower = st.number_input("Earliest transit days", min_value=0, max_value=365, value=None)
            upper = st.number_input("Latest transit days", min_value=0, max_value=365, value=None)
        added = st.form_submit_button("Save quote", type="primary")

    if added:
        try:
            quote = create_quote(
                carrier=carrier, service=service, total_text=total, complete_total=complete,
                shipping_date=ship, obtained=obtained, guarantee=guarantee, terms=terms,
                qualifications=qualifications, estimate_type=estimate_type,
                delivery_date=delivery, lower=lower, upper=upper,
            )
        except ValueError as error:
            st.error(str(error))
        else:
            quotes = [*quotes, quote]
            save_quotes(quotes)
            st.success("User-entered quote saved.")

st.subheader("Saved user-entered quotes")
priority = shipment["priority"]
st.caption(f"Saved preference: {priority}. Ranks apply only within matching comparison groups, shipping dates and guarantee statuses.")
if priority == "Cheapest":
    st.caption("Lowest complete USD total ranks first.")
elif priority == "Fastest":
    st.caption("Compare like delivery estimate types. Earlier dates or shorter latest transit rank first, then earlier window starts.")
else:
    st.caption("Balanced score = 60% normalized total + 40% normalized latest delivery time. Lower is better. Each measure is scaled from 0 to 1 within its group. Equal values contribute 0.")
if not quotes:
    st.write("No quotes saved. Obtain two comparable quotes to see a ranking.")
    st.stop()

rows = compare_quotes(quotes, priority, shipment["shipping_date"])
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
        "Guarantee": row.quote.guarantee,
        "Conditions group": row.quote.terms,
        "Qualifications": row.quote.qualifications,
        "Source entered": row.quote.source,
        "Obtained": row.quote.obtained,
        "Balanced score": f"{row.score:.3f}" if row.score is not None else "—",
        "Unranked reason": row.reason,
    } for row in rows
]), hide_index=True)

selected = st.selectbox("Quote to remove", range(len(quotes)),
                        format_func=lambda i: f"{i + 1}. {quotes[i].carrier} · {quotes[i].service}")
if st.button("Remove selected quote"):
    save_quotes([quote for index, quote in enumerate(quotes) if index != selected])
    st.rerun()
