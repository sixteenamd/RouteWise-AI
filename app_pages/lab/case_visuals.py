"""Responsive diagrams shared only by the prediction case study."""
from html import escape

import streamlit as st


def cards(*items):
    body = "".join(f"<article><small>{escape(title)}</small><b>{escape(value)}</b>"
                   f"<span>{escape(note)}</span></article>" for title, value, note in items)
    st.html(f'<div class="rw-case-grid">{body}</div>')


def architecture():
    st.subheader("One parcel, two questions")
    st.write("How long might delivery take? How often do simulated parcels like this miss the service deadline? "
             "RouteWise answers each separately, then compares six services against your priorities.")
    st.caption("Open a node to inspect its role. Teal marks fitted models, blue marks rules and purple marks optional tools.")

    def node(label, role, text, kind="fit"):
        return (f'<details data-kind="{kind}"><summary><small>{role}</small>{label}</summary>'
                f'<div>{text}</div></details>')

    groups = [
        node("Shipment", "Prepare", "Validated parcel → state and time proxies → encoded inputs. "
             "Your requested date and prices bypass the estimators.", "rule"),
        node("Ridge → days", "Duration", "The active linear model predicts elapsed days. A margin from "
             "2023 errors turns the point into a nominal 90% interval.") +
        node("Logistic → risk", "Classification", "A classifier scores a service miss. A second logistic fit "
             "maps that score to a calibrated probability.") +
        node("Random forest", "Side comparison", "A separate fitted ensemble predicts days for exploration. "
             "Its outputs stop here and never feed the ranking.", "side"),
        node("Window → fit", "Calendar", "Round the Ridge bounds outward and compare dates with Deliver by.", "rule") +
        node("Rank services", "Decision", "The priority rule combines eligible windows, duration, risk and "
             "compatible pricing evidence. No carrier-selection model is trained.", "rule"),
        node("Recommendation", "Result", "Review the leader, exceptions and uncertainty before booking.", "rule") +
        node("Ask RouteWise", "Optional", "The assistant explains evidence locally or through authorized "
             "OpenAI conversation. It does not generate the predictions or set prices.", "side"),
    ]
    st.html('<div class="rw-case-map">' + '<i aria-hidden="true">→</i>'.join(
        f"<div>{group}</div>" for group in groups) + '</div>')


def window(run):
    ship, due = run.shipment["shipping_date"], run.shipment.get("deliver_by")
    low, high = run.case["interval"]
    days = run.case["days"]
    offset = (due - ship).days if due else None
    span = max(high, offset or 0, 1) * 1.04
    marker = "" if due is None else f'<em style="left:{100*offset/span}%"></em>'
    wanted = f"┊ Deliver by {due}" if due else "No requested date"
    status, slack = run.deadline
    fit = f"{status} · {slack:+d} days of slack" if slack is not None else "No deadline assessment"
    st.html(f"""
        <section class="rw-case-window">
         <header><small>● Ridge · {days:.2f} days</small><span>{wanted}</span></header>
         <div class="rw-case-axis" aria-hidden="true">
          <i style="left:{100*low/span}%;width:{100*(high-low)/span}%"></i>
          <b style="left:{100*days/span}%"></b>{marker}
         </div>
         <footer><span>Ship {ship} · nominal 90% band {low:.2f}–{high:.2f} days</span><span>{fit}</span></footer>
         <strong>Calendar window · {run.window[0]} to {run.window[1]}</strong>
        </section>""")
    st.caption("The dot shows elapsed days. The band shows the interval before rounding. Slack compares "
               "the rounded window end with the requested day. Change Deliver by to move the dashed line.")
