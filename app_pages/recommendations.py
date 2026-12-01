import streamlit as st

from src.ai_explanations import (
    ExplanationError, MAX_QUESTION, RequestAllowance, SESSION_LIMIT, explain, grounded_topics,
)

st.title("AI Recommendations")
st.info("Coming Soon for shipping recommendations.")
st.subheader("Explain a historical duration prediction")
result = st.session_state.get("olist_duration_explanation")
if result is None:
    st.caption("Generate a Historical ML Demo prediction first, then return here.")
    st.stop()

topics = grounded_topics(result)
st.write(topics["prediction"])
st.caption(topics["scope"])

try:
    settings = st.secrets.get("olist_explanations", {})
    key = st.secrets.get("OPENAI_API_KEY", "")
    model = settings.get("model", "")
    approved = settings.get("approved_models", [])
    enabled = (
        settings.get("enabled") is True
        and isinstance(key, str) and bool(key.strip())
        and isinstance(model, str) and bool(model.strip())
        and isinstance(approved, list) and model in approved
        and type(settings.get("process_requests")) is int
        and 1 <= settings["process_requests"] <= 100
    )
except (FileNotFoundError, TypeError, ValueError):
    enabled = False

if not enabled:
    st.caption("Online explanations are disabled.")
    st.write(topics["accuracy"])
    st.stop()


@st.cache_resource
def process_allowance():
    # Deliberately independent of UI, sessions, and secret changes.
    return RequestAllowance(st.secrets["olist_explanations"]["process_requests"])


st.caption("Your question is sent to OpenAI. Leave out names, addresses, and other personal details.")
with st.form("olist_explanation"):
    question = st.text_input("Ask about this prediction", max_chars=MAX_QUESTION)
    submitted = st.form_submit_button("Ask OpenAI")

if submitted:
    count = st.session_state.get("olist_explanation_count", 0)
    if count >= SESSION_LIMIT:
        st.warning("This session has reached its explanation request limit.")
        st.write(topics["accuracy"])
    elif not question.strip():
        st.warning("Enter a question about the estimate.")
    else:
        st.session_state["olist_explanation_count"] = count + 1
        try:
            st.write(explain(question, result, key=key, model=model, allowance=process_allowance()))
        except ExplanationError as error:
            st.warning(str(error))
            st.write(topics["accuracy"])
