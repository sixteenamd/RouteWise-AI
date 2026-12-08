import os
import sqlite3
from base64 import b64encode
from pathlib import Path

import skops.io
import streamlit as st
from streamlit.errors import StreamlitSecretNotFoundError

from app_pages.education_advisories import current_alerts
from app_pages.education_history import viewer_history
from src.education.advisories import USPS_INDUSTRY_NOTICES, USPS_SOURCE, fresh
from src.education.assistant import USPS_UNCHECKED, answer as tool_answer, offline_intent
from src.education.openai_intent import classify
from src.education.prediction import model_comparison
from src.education.tracking import tracking_records
from src.us_simulation.lab import load_simulation

from src.offline_shipping_guidance import guide
from src.state import get_saved_quotes, get_saved_shipment

MARK = Path(__file__).resolve().parents[1] / "assets/routewise-mark.png"
st.title("Ask RouteWise")
PROMPTS = (
    "Why did RouteWise recommend this carrier?",
    "Which carrier would be faster?",
    "What is the cheapest option that meets my deadline?",
    "What happens if there is a snowstorm?",
    "What did I pay last time?",
    "Which carrier have I used most often?",
    "Are there any USPS delays?",
)

def render_message(role, message):
    with st.chat_message(role, avatar=str(MARK) if role == "assistant" else None):
        status, link, note = message.partition(USPS_SOURCE)
        if role == "assistant" and link and status == f"{USPS_UNCHECKED}\n":
            st.text(USPS_UNCHECKED)
            st.markdown(f"[Official USPS service alerts]({USPS_SOURCE}) · "
                        f"[USPS PostalPro notices]({USPS_INDUSTRY_NOTICES})")
            if note.strip():
                st.text(note.strip())
        else:
            lines = message.splitlines()
            sources = [line for line in lines if role == "assistant" and
                       line.startswith("https://www.usps.com/business/prices/") and
                       line.endswith(".csv") and line.isascii() and not any(ch.isspace() for ch in line)]
            st.text("\n".join(line for line in lines if line not in sources))
            for source in sources:
                st.link_button("USPS retail price table", source, icon=":material/open_in_new:")


def setting(key):
    if key in os.environ:
        return os.environ[key]
    try:
        return st.secrets.get("routewise_assistant", {}).get(key, "")
    except (StreamlitSecretNotFoundError, AttributeError):
        return ""


approved = setting("ROUTEWISE_AI_ENABLED") == "true"
ledger = setting("ROUTEWISE_AI_BUDGET_DB") if approved else ""
try:
    cap = int(setting("ROUTEWISE_AI_CAP_CENTS")) if approved else 0
except (TypeError, ValueError):
    cap = 0
key = setting("OPENAI_API_KEY") if approved and ledger and 1 <= cap <= 1000 else ""

if key:
    st.caption("RouteWise answers from local tools. Opt in to send only the question text to OpenAI for routing.")
    use_ai = st.checkbox("Use OpenAI to interpret this question")
else:
    st.caption("Offline shipping guidance · Models, saved history and public advisories. Online AI is disabled.")
    use_ai = False
shipment = get_saved_shipment()
quotes = get_saved_quotes()
if shipment:
    icon = b64encode(MARK.read_bytes()).decode("ascii")
    deadline = shipment.get("deliver_by")
    requested = f" · Deliver by {deadline:%b %d, %Y}" if deadline else ""
    st.markdown(
        f'<div class="rw-context"><img alt="" src="data:image/png;base64,{icon}"><strong>Current shipment</strong>'
        f'{shipment["origin_zip"]} → {shipment["destination_zip"]} · {shipment["weight"]:g} lb · {shipment["priority"]}{requested}</div>',
        unsafe_allow_html=True,
    )
else:
    st.page_link("app_pages/shipment_input.py", label="Plan a shipment to ask about its results")
guaranteed = st.session_state.get("guaranteed_only", False)
store = viewer_history()
result = st.session_state.get("education_result")
if result and result["shipment"] != shipment:
    result = None
context = (shipment, quotes, guaranteed, store.owner)
if st.session_state.get("guidance_context") != context:
    st.session_state["guidance_context"] = context
    st.session_state["guidance_messages"] = []
    st.session_state["guidance_topic"] = None
if st.session_state["guidance_messages"] and st.button("Clear conversation", type="tertiary"):
    st.session_state["guidance_messages"] = []
    st.session_state["guidance_topic"] = None

for role, message in st.session_state["guidance_messages"]:
    render_message(role, message)

prompt = None
with st.expander("Suggested questions", expanded=not st.session_state["guidance_messages"]):
    for column, questions in zip(st.columns(2), (PROMPTS[:3], PROMPTS[3:])):
        for question in questions:
            if column.button(question):
                prompt = question
question = st.chat_input("Ask about shipping or U.S. research", max_chars=500) or prompt
if question and question.strip():
    prior = st.session_state["guidance_topic"]
    topic = classify(question, key=key, ledger=ledger, cap=cap, approved=True) if use_ai else None
    topic = topic or offline_intent(question, prior)
    response = None
    if topic != "general":
        relevant = (result["origin"], result["destination"]) if result else ()
        alerts = {
            state: snapshot for state, snapshot in st.session_state.get("education_alerts", {}).items()
            if state in relevant
        }
        if topic == "weather":
            for state in dict.fromkeys(relevant):
                if not fresh(alerts.get(state)):
                    try:
                        alerts[state] = current_alerts(state)
                    except (OSError, ValueError, AttributeError):
                        pass
            st.session_state["education_alerts"] = alerts

        def reevaluate(context, weather):
            try:
                models, _ = st.cache_resource(load_simulation)()
                return model_comparison(models, shipment, context["origin"], context["destination"],
                                        context["selected"], weather)
            except (ValueError, OSError, KeyError, skops.io.exceptions.UntrustedTypesFoundException):
                raise ValueError("Prediction unavailable.") from None

        records, tracking = [], []
        if topic in ("similar", "history", "cost", "actual_transit", "transit_comparison", "most_used", "spending", "tracking"):
            try:
                records = store.records()
                if topic in ("tracking", "actual_transit", "transit_comparison"):
                    tracking = tracking_records(store)
            except (OSError, sqlite3.Error):
                response = "Your shipment history is unavailable."
        if response is None:
            conditions = st.session_state.get("education_conditions") or {}
            response = tool_answer(
                topic, question, records=records, shipment=shipment, result=result,
                quotes=quotes, alerts=alerts, usps_note=st.session_state.get("education_usps_note", ""),
                predict=reevaluate, tracking=tracking,
                conditions=conditions["endpoints"] if conditions.get("shipment") == shipment and conditions else (),
            )
    if response is None:
        topic, response = guide(question, prior, shipment, quotes, guaranteed)
    st.session_state["guidance_topic"] = topic
    st.session_state["guidance_messages"] = (
        st.session_state["guidance_messages"] + [("user", question), ("assistant", response)]
    )[-8:]
    render_message("user", question)
    render_message("assistant", response)
