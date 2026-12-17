"""Ask RouteWise. Only explicit submissions below can spend an API reservation."""
import os
import sqlite3
import time
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import streamlit as st
from streamlit.errors import StreamlitSecretNotFoundError

from app_pages.education_advisories import current_alerts
from app_pages.education_history import viewer_history
from src.education import conversation as chat
from src.education import openai_intent as ai
from src.education.advisories import USPS_INDUSTRY_NOTICES, USPS_SOURCE, fresh
from app_pages.assistant_charts import render_report
from src.education import analyst_tools
from src.education.assistant_tools import collect, Evidence
from src.education.assistant_scenarios import Scenario
from src.us_simulation.lab import load_public_simulation
from src.education.demo_history import PROFILE
from src.education.prediction_workflow import DURATION_MODEL_KEY, explanation_context
from src.state import get_saved_quotes, get_saved_shipment

MARK = Path(__file__).resolve().parents[1] / "assets/routewise-mark.png"
PAGES = {"Machine Learning Lab": "machine_learning_lab", "Shipment Planner": "shipment_input",
         "Delivery Dashboard": "ml_predictions", "My Shipments": "business_analytics"}
PROMPTS = {
    "Shipping decisions": ("Why recommend this carrier for my shipment?",
                           "What happens if I need delivery two days earlier?",
                           "How could I reduce the cost of this shipment?",
                           "How would severe weather affect my options?"),
    "Business analytics": ("From my shipments, what is my average spending on shipping packages?", "How much have I spent on shipping?", "Which carrier performed best in my recorded history?",
                           "Where could I reduce shipping expenses?", "How accurate have my delivery predictions been?"),
    "Machine learning": ("How did RouteWise predict this delivery time?", "Why did Ridge outperform Random Forest?",
                         "Explain our model evaluation results.", "What limits our synthetic research?",
                         "How could we improve the model with real-world data?"),
    "External research": ("Are there any USPS delays?", "Research current carrier dimensional weight policies.",
                          "Find current carrier service advisories.", "Explain recent developments in logistics optimization.",
                          "Find authoritative resources for learning about prediction intervals."),
}
state = st.session_state


def setting(key):
    if key in os.environ:
        return os.environ[key]
    try:
        return st.secrets.get("routewise_assistant", {}).get(key, "")
    except (StreamlitSecretNotFoundError, AttributeError):
        return ""


def clear():
    state.guidance_messages = []
    state.guidance_turns = []
    state.guidance_memory = []
    state.guidance_topic = None
    state.guidance_query = None
    state.guidance_online_query = None
    state.guidance_scenario = Scenario()


def queue(prompt=None):
    state.guidance_pending = (uuid4().hex, prompt or state.get("ask_input", ""))


def failed(error):
    state.routewise_ai_state = error.state
    state.guidance_error = str(error)
    state.guidance_retry = time.monotonic() + (60 if error.state == ai.LIMIT else 20)


def connected():
    state.routewise_ai_state = ai.ONLINE
    state.guidance_error = ""
    state.guidance_retry = 0


def preference(label, key, default):
    # The shadow value survives Streamlit removing the widget on page changes.
    widget = "ask_" + key
    if widget not in state:
        state[widget] = state.get("guidance_" + key, default)
    value = st.checkbox(label, key=widget)
    state["guidance_" + key] = value
    return value


def controls():
    enabled = settings.ready and settings.conversation
    web = False
    legacy = False
    with st.expander("Assistant settings & diagnostics"):
        if enabled:
            enabled = not preference("Offline mode", "offline", False)
            if enabled and settings.research and settings.searches and settings.tools:
                web = preference("Allow public web research", "search", True)
            st.caption("OpenAI can receive a filtered question, recent online discussion, selected project passages "
                       "and relevant package measurements, modeled results, eligible quote amounts or history aggregates. "
                       "Web research uses a separate fixed public topic without your text or records. "
                       "Requests set store=false. Provider retention rules still apply.")
        elif settings.ready:
            st.caption("Limited compatibility mode. The owner has not authorized conversational sharing. "
                       "Only keyword routing and approved model context are available after a connection check.")
        elif settings.enabled:
            st.caption("Check the project key, supported model, ledger path, spending cap and configured limits.")
        if settings.ready:
            st.caption(f"{settings.model} · Connection test makes one billable request. "
                       "The local estimate includes reservations and can reset on redeploy. Check OpenAI billing.")
            if st.button("Test OpenAI connection", disabled=state.get("guidance_offline", False)):
                try:
                    with st.spinner("Checking the connection…"):
                        ai.test_connection(settings, session, uuid4().hex)
                    connected()
                except ai.Unavailable as error:
                    failed(error)
            if not settings.conversation and state.routewise_ai_state == ai.ONLINE:
                legacy = st.checkbox("Use OpenAI for this conversation", key="routewise_ai_opt_in",
                                     help="Sends shipping keywords and limited synthetic scenario facts only.")
        diagnostic = st.container()
    return enabled, web, legacy, diagnostic


def render(turn, current):
    with st.chat_message("user"):
        st.text(turn["question"])
    with st.chat_message("assistant", avatar=str(MARK)):
        if turn["context"] != current:
            st.caption("Earlier shipment context · ask again for updated results")
        st.caption(turn["label"])
        if turn["label"].startswith("Local fallback"):
            st.caption(turn.get("fallback", "Online answer unavailable. Using local evidence only."))
        if turn["ai"]:
            st.markdown(turn["ai"].replace("$", r"\$"), unsafe_allow_html=False)
        if turn["local"]:
            if turn["ai"]:
                st.markdown("**RouteWise evidence**")
            local_text = turn["local"]
            if USPS_SOURCE in local_text:
                note, _, rest = local_text.partition(USPS_SOURCE)
                st.text(note.strip())
                st.markdown(f"[Official USPS service alerts]({USPS_SOURCE}) · "
                            f"[USPS PostalPro notices]({USPS_INDUSTRY_NOTICES})")
                if rest.strip():
                    st.text(rest.strip())
            elif turn["ai"] and len(local_text) > 440:
                with st.expander("Calculation details and limitations"):
                    st.text(local_text)
            else:
                st.text(local_text)
        if turn.get("report"):
            render_report(turn["report"], turn["id"])
        if turn["sources"]:
            with st.expander("Explore the evidence"):
                for source in turn["sources"]:
                    st.caption(f"{source.title} · {source.section} · {source.version}")
                    st.text(source.text)
                for page in dict.fromkeys(source.page for source in turn["sources"]):
                    st.page_link("app_pages/" + PAGES[page] + ".py", label=page)


def answer(request_id, question):
    prior = state.guidance_topic
    plan = chat.public_topic(question)
    online = (automatic or limited) and time.monotonic() >= state.guidance_retry
    search = bool(online and web_enabled and plan)
    label = "Local guidance"
    if settings.ready and not settings.conversation and not limited:
        label += " · owner has not enabled conversational sharing"
    if automatic and not online:
        label = "Local fallback · " + state.routewise_ai_state
    if chat.blocked(question) or (settings.key and settings.key in question):
        return dict(question="Sensitive request withheld", ai="", label=label, context=context, sources=[],
                    local="I can explain RouteWise and your own records. Keep secrets and personal identifiers out of chat.")
    call = report = None
    if automatic and online and not plan and not chat.requests_external(question):
        if settings.tools:
            try:
                call = analyst_tools.choose(settings, session, request_id + ":select", question,
                                            state.guidance_online_query, prior, state.guidance_memory,
                                            bool(shipment or state.guidance_scenario.fields), store.demo)
            except ai.Unavailable as error:
                failed(error)
                online = False
                label = "Local fallback"
        else:
            online = False
            label = "Local guidance · tools disabled"
    if plan:
        # Public research never executes or forwards a coincident private analytics query.
        call = analyst_tools.Call("usps" if analyst_tools.topic_for(question, prior) == "usps" else "general")
    call = call or analyst_tools.local_call(question, state.guidance_query, prior, store.demo)
    topic = call.topic
    if limited and online and topic != "prediction_workflow":
        try:
            suggestion = ai.choose_tool(settings, session, request_id + ":route", question, prior)
            if topic == "general":
                topic = suggestion
        except ai.Unavailable as error:
            failed(error)
            online = False
            label = "Local fallback"
    relevant = (result["origin"], result["destination"]) if result else ()
    alerts = {s: v for s, v in state.get("education_alerts", {}).items() if s in relevant}
    if topic == "weather" and not plan and (not call.item or analyst_tools.topic_for(question, prior) == "weather"):
        for code in dict.fromkeys(relevant):
            if not fresh(alerts.get(code)):
                try:
                    alerts[code] = current_alerts(code)
                except (OSError, ValueError, AttributeError):
                    pass
    conditions = state.get("education_conditions") or {}
    memory = state.guidance_memory
    if topic == "clarify_filters":
        online = False
        ev = Evidence(topic, "I couldn't apply those filters safely. Which carrier, service and ship dates should I compare?")
    elif call.query:
        ev, report = analyst_tools.history_answer(store, call.query)
        if not report or limited:
            online = False
    else:
        ev = collect("general" if search else topic, question, prior=prior, shipment=shipment, result=result, quotes=quotes, store=store,
                     scenario=state.guidance_scenario, confirmations=state.get("education_zip_confirmations", {}),
                     loader=st.cache_resource(load_public_simulation), previous_question=memory[-1]["question"] if memory else "",
                     model=model, guaranteed=guaranteed, alerts=alerts, note=state.get("education_usps_note", ""),
                     conditions=conditions["endpoints"] if conditions.get("shipment") == shipment and conditions else ())
    if report and label == "Local guidance":
        label = "Local calculations"
    local_text = ev.local_text
    if plan and not search and topic != "usps":
        local_text = ("Check each carrier’s current divisor, rounding rules and size exceptions. Compare the "
                      "greater of dimensional and actual weight under the applicable terms."
                      if "dimensional" in plan[1] else "Check the relevant official source before acting.")
        ev.sources = []
    if search:
        local_text = "Current information could not be verified. Check the official source before relying on it."
        ev.sources = []
    generated = ""
    if (plan or chat.requests_external(question)) and not search:
        local_text = "Public web research was not performed. Current external information is unverified.\n" + local_text
        online = False
    if online:
        try:
            if automatic:
                with st.spinner("Researching public sources…" if search else "Interpreting RouteWise evidence…"):
                    generated = chat.respond(settings, session, request_id, question, ev.facts, ev.sources,
                                             memory, web=search, call=call.item)
                if search:
                    label = "Public research · OpenAI"
                elif any(key in ev.facts for key in ("services", "selected_scenario", "aggregate", "user_entered")):
                    label = "Local calculations · explained by OpenAI"
                else:
                    label = "OpenAI response"
                if search:
                    local_text = "Public information only. No shipment calculations or carrier terms were changed."
                    ev.sources = []
                else:
                    turn = dict(question=chat.sanitize(question), explanation=chat.sanitize(generated)[:650])
                    state.guidance_memory = chat.memory_tail([*memory, turn], settings.memory)
                    if report:
                        local_text = "\n".join(line for line in report["lines"] if line not in generated)
                    # A resolved clarification already contains the exact local question.
                    if ev.facts.get("follow_up") and ev.facts["follow_up"] in generated:
                        local_text = ""
                    if topic == "general" and ev.topic in ("help", "research") and not ev.facts.get("missing") and not ev.facts.get("evaluation"):
                        local_text = ev.sources[0].text if ev.sources and ev.sources[0].id.startswith("active-") else ""
                connected()
            elif topic == "prediction_workflow":
                restricted = explanation_context(ev.facts["focus"], ev.report, ev.exploration)
                local_text = ai.add_prediction_context(settings, session, request_id + ":workflow", restricted,
                                                       ev.report, local_text, exploration=ev.exploration)
                label = "Local evidence · OpenAI paragraph selection"
            elif topic != "usps":
                local_text = ai.describe_result(settings, session, request_id + ":describe", ev.topic, local_text)
                label = "Local evidence · OpenAI organization"
        except ai.Unavailable as error:
            failed(error)
            label = "Local fallback · public research unavailable" if search else "Local fallback"
    state.guidance_topic = None if search else ev.topic
    state.guidance_query = call.query if report else None
    state.guidance_online_query = state.guidance_query if call.item else None
    if ev.scenario is not None and not search:
        state.guidance_scenario = ev.scenario
    fallback = "OpenAI request unavailable. Using local guidance. See diagnostics for details."
    if state.routewise_ai_state == ai.LIMIT or "429" in state.guidance_error:
        fallback = "Usage or quota limit reached. Using local guidance. See diagnostics for details."
    elif "ungrounded response" in state.guidance_error:
        fallback = "I couldn’t verify the online answer. Here is the local analysis."
    if store.demo:
        label += " · Fictional demonstration history · " + PROFILE
    return dict(question=chat.sanitize(question), context=context, ai=generated, local=local_text,
                label=label, sources=ev.sources, fallback=fallback, report=report, id=request_id)


st.title("Ask RouteWise")
settings = ai.load_settings(setting)
store = viewer_history()
shipment, quotes = get_saved_shipment(), get_saved_quotes()
result = state.get("education_result")
if result and result["shipment"] != shipment:
    result = None
guaranteed = state.get("guaranteed_only", False)
model = state.get(DURATION_MODEL_KEY, "ridge")
identity = (st.user.get("iss"), st.user.get("sub"))
scope = sha256(repr((store.owner, store.demo, identity, settings, settings.key)).encode()).hexdigest()
if state.get("guidance_scope") != scope:
    clear()
    state.guidance_scope = scope
    state.routewise_ai_state = ai.UNVERIFIED if settings.ready else ai.OFFLINE
    state.guidance_retry = 0
    state.guidance_error = ""
    for key in ("guidance_pending", "routewise_ai_opt_in", "guidance_search", "ask_search"):
        state.pop(key, None)
session = state.setdefault("routewise_ai_session", uuid4().hex)
context = sha256(repr((shipment, quotes, guaranteed, model, result and result["selected"],
                       result and result["weather"])).encode()).hexdigest()
if state.get("guidance_context") != context:
    state.guidance_context = context
    state.guidance_topic = None
    state.guidance_query = None
    state.guidance_online_query = None
    state.guidance_scenario = Scenario()
    state.guidance_memory = []

top, reset = st.columns([3, 1])
status = top.empty()
if state.guidance_turns:
    reset.button("Clear conversation", on_click=clear)
if shipment:
    deadline = shipment.get("deliver_by")
    requested = f" · Deliver by {deadline:%b %d, %Y}" if deadline else ""
    st.markdown(f'<div class="rw-context"><strong>Current shipment</strong>{shipment["origin_zip"]} → '
                f'{shipment["destination_zip"]} · {shipment["weight"]:g} lb · {shipment["priority"]}{requested}</div>',
                unsafe_allow_html=True)
else:
    st.caption("You can describe a parcel here with ZIP codes, weight, box dimensions and dates. "
               "Chat comparisons leave your saved decisions unchanged.")
if store.demo:
    st.info(f"Fictional demonstration history · {PROFILE}")
automatic, web_enabled, limited, diagnostics = controls()
if automatic:
    st.caption("A private question can use two requests for tool selection and explanation. OpenAI receives filtered questions, recent chat, relevant filters and facts or aggregates. "
               "Omit private details. Switch to offline mode in settings."
               + (" Web research sends only public topics." if web_enabled else ""))
if settings.ready and not settings.conversation:
    st.caption("Conversational OpenAI is off in owner settings. A connection check alone cannot enable it.")
if state.guidance_scenario.fields or state.guidance_scenario.priority or state.guidance_scenario.weather:
    st.caption("Exploring a chat scenario. Say “reset scenario” to return to your saved shipment.")
if not state.guidance_turns:
    st.subheader("What would you like to explore?")
    for tab, prompts in zip(st.tabs(list(PROMPTS)), PROMPTS.values()):
        with tab:
            for i, column in enumerate(st.columns(2)):
                for prompt in prompts[i::2]:
                    column.button(prompt, on_click=queue, args=(prompt,), use_container_width=True)
for item in state.guidance_turns:
    render(item, context)
st.chat_input("Ask about shipping, your records or machine learning", key="ask_input", max_chars=1000, on_submit=queue)
pending = state.pop("guidance_pending", None)
if pending and pending[1].strip():
    started = time.monotonic()
    turn = answer(*pending)
    state.guidance_latency = time.monotonic() - started
    state.guidance_turns = [*state.guidance_turns, turn][-8:]
    combined = "\n\n".join(filter(None, (turn["ai"], turn["local"])))
    state.guidance_messages = [*state.guidance_messages, ("user", turn["question"]), ("assistant", combined)][-16:]
    st.rerun()

status.caption(state.routewise_ai_state if automatic or not settings.conversation else ai.OFFLINE)
if state.guidance_turns and "guidance_latency" in state:
    diagnostics.caption(f"Last answer including local work · {state.guidance_latency:.2f} seconds")
if state.guidance_error and (automatic or not settings.conversation):
    diagnostics.warning(state.guidance_error)
if settings.ready:
    try:
        used = ai.budget_used(settings.ledger)
        diagnostics.caption(f"Estimated reserved or spent {used}¢ · {max(0, settings.cap - used)}¢ remaining "
                            f"of {settings.cap}¢ on this instance.")
    except (sqlite3.Error, OSError, TypeError, ValueError):
        diagnostics.caption("Local budget estimate unavailable.")
