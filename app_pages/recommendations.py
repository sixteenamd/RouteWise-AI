import os
import sqlite3
from base64 import b64encode
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import skops.io
import streamlit as st
from streamlit.errors import StreamlitSecretNotFoundError

from app_pages.education_advisories import current_alerts
from app_pages.education_history import viewer_history
from src.education.advisories import USPS_INDUSTRY_NOTICES, USPS_SOURCE, fresh
from src.education.assistant_history import HISTORY_INTENTS
from src.education.demo_history import AS_OF, PROFILE
from src.education.assistant import USPS_UNCHECKED, answer as tool_answer, offline_intent
from src.education import openai_intent as ai
from src.education.prediction import model_comparison, recommendation, service_name
from src.education.prediction_workflow import (
    DURATION_MODEL_KEY, duration_comparison, explanation_context, explore_duration, reviewed_report, workflow_focus,
)
from src.education.tracking import tracking_records
from src.us_simulation.lab import load_simulation

from src.offline_shipping_guidance import guide
from src.state import get_saved_quotes, get_saved_shipment

MARK = Path(__file__).resolve().parents[1] / "assets/routewise-mark.png"
st.title("Ask RouteWise")
PROMPTS = (
    "Why did you recommend this carrier for my current shipment?",
    "What is the cheapest option that meets my deadline?",
    "How did RouteWise predict this delivery time?",
    "What does the predicted interval mean?",
    "How do the models differ for this shipment?",
    "What do MAE and interval coverage mean?",
    "What happens if there is a snowstorm?",
    "How much did I spend on shipping last month?",
    "What did I pay the last time I sent a similar package to Denver?",
    "How can I reduce shipping costs without sacrificing delivery performance?",
    "How accurate have RouteWise's delivery predictions been?",
    "Which packages are still in transit?",
    "Are there any USPS delays?",
)
DEMO_NOTICE = f"Fictional demonstration history · {PROFILE}"
HISTORY_TOOLS = {*HISTORY_INTENTS, "similar", "history", "cost", "actual_transit", "transit_comparison",
                 "most_used", "spending", "tracking", "missed_customer_deadlines"}


def render_message(role, message):
    with st.chat_message(role, avatar=str(MARK) if role == "assistant" else None):
        if role == "assistant" and message.startswith(DEMO_NOTICE + "\n"):
            st.caption(DEMO_NOTICE)
            message = message.partition("\n")[2]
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


settings = ai.load_settings(setting)
connection = ai.OFFLINE
use_ai = False
if settings.ready:
    config_id = sha256(f"{settings.key}:{settings.model}:{settings.ledger}:{settings.cap}".encode()).hexdigest()
    if st.session_state.get("routewise_ai_config") != config_id:
        st.session_state["routewise_ai_config"] = config_id
        st.session_state["routewise_ai_state"] = ai.UNVERIFIED
        st.session_state["routewise_ai_session"] = uuid4().hex
        st.session_state.pop("routewise_ai_opt_in", None)
    ai_session = st.session_state["routewise_ai_session"]
    if st.button("Test OpenAI connection", help="This sends one minimal billable request. Continue only when authorized."):
        with st.spinner("Testing OpenAI with a minimal request…"):
            try:
                ai.test_connection(settings, ai_session, uuid4().hex)
                st.session_state["routewise_ai_state"] = ai.ONLINE
            except ai.Unavailable as error:
                st.session_state["routewise_ai_state"] = error.state
                st.warning(str(error))
    connection = st.session_state["routewise_ai_state"]
    if connection == ai.ONLINE:
        use_ai = st.checkbox(
            "Use OpenAI for this conversation", key="routewise_ai_opt_in",
            help="Sends shipping keywords. Recommendation explanations also send selected shipment and modeled "
                 "results. Prediction workflow questions can send the selected duration model and its synthetic "
                 "service, weather, duration and interval, plus the separate risk estimate. ZIP codes and history stay local.",
        )
elif settings.enabled:
    st.caption("Check the API key, model and spending-cap settings to configure OpenAI.")
status_holder = st.empty()
status_holder.caption(connection)
st.caption("Ask about your shipment, saved delivery decisions, public weather, or recorded shipping performance.")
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
if store.demo:
    st.info(DEMO_NOTICE)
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
    for column, questions in zip(st.columns(2), (PROMPTS[::2], PROMPTS[1::2])):
        for question in questions:
            if column.button(question):
                prompt = question
question = st.chat_input("Ask about shipping or U.S. research", max_chars=500) or prompt
if question and question.strip():
    prior = st.session_state["guidance_topic"]
    topic = offline_intent(question, prior)
    request_id = uuid4().hex
    used_online = use_ai and topic == "prediction_workflow"
    if use_ai and not used_online:
        try:
            with st.spinner("Choosing a shipping analysis…"):
                suggested = ai.choose_tool(settings, ai_session, request_id + ":route", question, prior)
            topic = suggested if topic == "general" else topic
            used_online = True
        except ai.Unavailable as error:
            st.session_state["routewise_ai_state"] = error.state
            status_holder.caption(error.state)
            st.warning(str(error))
    prediction_report, exploration, comparison = None, None, None
    if topic == "prediction_workflow":
        focus = workflow_focus(question) or "workflow"
        selected_model = st.session_state.get(DURATION_MODEL_KEY, "ridge")
        prediction_report = reviewed_report()
        if focus == "models":
            comparison = duration_comparison(shipment, result)
            exploration = comparison[1] if selected_model == "random_forest" else comparison[0]
        else:
            exploration = explore_duration(shipment, result, selected_model)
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
        if topic in HISTORY_TOOLS:
            try:
                records = store.records()
                if topic in (*HISTORY_INTENTS, "tracking", "actual_transit", "transit_comparison"):
                    tracking = tracking_records(store)
            except (OSError, ValueError, sqlite3.Error):
                response = "Your shipment history is unavailable."
        if response is None:
            conditions = st.session_state.get("education_conditions") or {}
            response = tool_answer(
                topic, question, records=records, shipment=shipment, result=result,
                quotes=quotes, alerts=alerts, usps_note=st.session_state.get("education_usps_note", ""),
                predict=reevaluate, tracking=tracking, today=AS_OF if store.demo else None,
                prediction_report=prediction_report, exploration=exploration, comparison=comparison,
                conditions=conditions["endpoints"] if conditions.get("shipment") == shipment and conditions else (),
            )
    if response is None:
        topic, response = guide(question, prior, shipment, quotes, guaranteed)
    if used_online and topic == "recommendation" and result and shipment:
        try:
            effective = shipment.copy()
            wording = question.casefold()
            if "cheapest" in wording:
                effective["priority"] = "Cheapest"
            elif "fastest" in wording or "faster" in wording:
                effective["priority"] = "Fastest"
            winner, reason = recommendation(result["options"], quotes, effective, result["speed"])
            if winner:
                case = winner["scenario"]
                facts = {
                    "preference": effective["priority"],
                    "weight_lb": shipment["weight"],
                    "dimensions_inches": [shipment[k] for k in ("length", "width", "height")],
                    "shipping_date": shipment["shipping_date"],
                    "requested_delivery_date": shipment.get("deliver_by"),
                    "recommended_service": service_name(winner["carrier"], winner["service"]),
                    "reason": reason,
                    "modeled_days": case["days"],
                    "modeled_service_deadline_miss_risk": case["delay_risk"],
                    "modeled_arrival_window": winner.get("window"),
                    "weather_scenario": case["weather"],
                    "limitations": "Synthetic simulation, not a validated real-world forecast; prices are not live quotes.",
                }
                with st.spinner("Explaining the recommendation…"):
                    explanation = ai.explain_recommendation(settings, ai_session, request_id + ":explain", facts)
                response = f"{explanation}\n\nLocal comparison: {response}"
        except ai.Unavailable as error:
            st.session_state["routewise_ai_state"] = error.state
            status_holder.caption(error.state)
            st.warning(str(error))
    elif used_online and topic != "usps":
        try:
            with st.spinner("Organizing the verified results…"):
                if topic == "prediction_workflow":
                    facts = explanation_context(focus, prediction_report, exploration)
                    response = ai.add_prediction_context(settings, ai_session, request_id + ":workflow",
                                                         facts, prediction_report, response, exploration=exploration)
                else:
                    response = ai.describe_result(settings, ai_session, request_id + ":describe", topic, response)
        except ai.Unavailable as error:
            st.session_state["routewise_ai_state"] = error.state
            status_holder.caption(error.state)
            st.warning(str(error))
    if store.demo:
        response = f"{DEMO_NOTICE}\n{response}"
    st.session_state["guidance_topic"] = topic
    st.session_state["guidance_messages"] = (
        st.session_state["guidance_messages"] + [("user", question), ("assistant", response)]
    )[-8:]
    render_message("user", question)
    render_message("assistant", response)
