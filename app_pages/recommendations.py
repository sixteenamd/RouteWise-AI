import streamlit as st

from src.offline_shipping_guidance import guide
from src.state import get_saved_quotes, get_saved_shipment

st.title("AI Recommendations")
st.caption("Offline shipping guidance. Online AI is disabled.")
shipment = get_saved_shipment()
historical = st.session_state.get("olist_duration_explanation")
quotes = get_saved_quotes()
guaranteed = st.session_state.get("guaranteed_only", False)
context = (shipment, historical, quotes, guaranteed)
if st.session_state.get("guidance_context") != context:
    st.session_state["guidance_context"] = context
    st.session_state["guidance_messages"] = []
    st.session_state["guidance_topic"] = None
if st.button("Clear conversation"):
    st.session_state["guidance_messages"] = []
    st.session_state["guidance_topic"] = None

for role, message in st.session_state["guidance_messages"]:
    with st.chat_message(role):
        st.text(message)

question = st.chat_input("Ask about shipping or a historical model", max_chars=500)
if question and question.strip():
    topic, answer = guide(question, st.session_state["guidance_topic"], shipment, historical, quotes, guaranteed)
    st.session_state["guidance_topic"] = topic
    st.session_state["guidance_messages"] = (
        st.session_state["guidance_messages"] + [("user", question), ("assistant", answer)]
    )[-8:]
    with st.chat_message("user"):
        st.text(question)
    with st.chat_message("assistant"):
        st.text(answer)
