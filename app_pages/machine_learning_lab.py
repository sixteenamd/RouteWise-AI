"""One destination for shipment comparisons, research and independent practice."""
from functools import partial

import streamlit as st
from skops.io.exceptions import UntrustedTypesFoundException

from app_pages import prediction_workflow, routing_research, us_simulation_lab
from app_pages.industry_research import industry_research
from app_pages.lab import predicts
from app_pages.lab.explore import cleaning, eda, explorer
from app_pages.lab.methodology import PROJECT_NOTES, SOURCE, methodology
from app_pages.lab.metrics import metrics
from app_pages.lab.playground import failures, playground, project, tuning
from app_pages.lab.research import research
from app_pages.lab.workflow import features, flow, splitting, uncertainty
from src.education.prediction_workflow import WORKFLOW_TAB
from src.ml_lab.curriculum import LESSONS

ACTIVITIES = (flow, explorer, cleaning, eda, features, splitting, partial(playground, False),
              partial(playground, True), metrics, uncertainty, tuning, failures,
              partial(research, "Severe stress"), partial(features, True), partial(flow, True), project)
OVERVIEW = "Lab overview"
CURRICULUM = "Explore the Curriculum"
RESEARCH = "Research dashboard"
ROUTING = "U.S. Last-Mile Routing Research"
SIMULATION = "U.S. Delivery Simulation Lab"
INDUSTRY = "Historical Industry Research"
METHODS = "Technical methodology and sources"
CHAPTERS = [f"{i}. {lesson.title}" for i, lesson in enumerate(LESSONS, 1)]
RELATED = {
    predicts.TITLE: (1, 5, 6, 7, 8, 9, 10, 13, 14),
    WORKFLOW_TAB: (5, 7, 8, 9, 10, 14),
    RESEARCH: (6, 7, 8, 9, 11, 12, 13, 14),
    ROUTING: (1, 5, 9),
    SIMULATION: (2, 10, 13, 14),
    INDUSTRY: (1, 2, 4),
    METHODS: (3, 6, 11, 15, 16),
}


def navigate(destination):
    st.session_state.lab_location = destination
    st.session_state.lab_menu = destination


def remember():
    st.session_state.lab_location = st.session_state.lab_menu


def links(destinations):
    for i, cell in enumerate(st.columns(min(3, len(destinations)))):
        for destination in destinations[i::3]:
            cell.button(destination, on_click=navigate, args=(destination,), use_container_width=True)


def overview():
    st.markdown('<section class="rw-decision"><div class="rw-scope">RouteWise AI · BSAN 750</div>'
                '<h2>How does a shipment become a prediction?</h2>'
                '<p>Trace an estimate, test a model or investigate the evidence behind a shipping decision. '
                'Explore any topic without entering a shipment.</p></section>', unsafe_allow_html=True)
    project_view, chapters = st.columns(2)
    project_view.button(predicts.TITLE, type="primary", on_click=navigate, args=(predicts.TITLE,),
                        use_container_width=True)
    project_view.caption("Trace a parcel through the fitted models and compare shipping decisions.")
    chapters.button(CURRICULUM, on_click=navigate, args=(CURRICULUM,), use_container_width=True)
    chapters.caption("16 independent chapters · Guided Learning, Technical Deep Dives and hands-on experiments")
    for label, description, destinations in (
        ("Models and evidence", "Compare an analyzed shipment or inspect the synthetic evaluations and sources.",
         [WORKFLOW_TAB, RESEARCH, METHODS]),
        ("Research studies", "Explore Amazon stop sequences, the earlier parcel simulator and published USPS history.",
         [ROUTING, SIMULATION, INDUSTRY]),
    ):
        with st.container(border=True):
            st.markdown(f"**{label}**")
            st.caption(description)
            links(destinations)


def curriculum():
    st.subheader("Explore the Curriculum")
    st.caption("Choose any chapter. Project examples use synthetic parcel outcomes. Additional algorithms "
               "and practice exercises illustrate general techniques.")
    for pair in (0, 2):
        for column, index in zip(st.columns(2), (pair, pair + 1)):
            with column.container(border=True, key=f"rw_panel_lab_unit_{index}"):
                st.markdown("**" + ("Understand the problem", "Build a model", "Challenge the results",
                                    "Make a decision")[index] + "**")
                for destination in CHAPTERS[index * 4:index * 4 + 4]:
                    st.button(destination, on_click=navigate, args=(destination,), use_container_width=True)


def activity(render):
    try:
        render()
    except (OSError, ValueError, ArithmeticError, UntrustedTypesFoundException):
        st.warning("This activity could not run with the available data. Check the selected inputs or restore "
                   "the reviewed reference files. Other chapters remain available.")


def chapter(index):
    lesson = LESSONS[index]
    number = index + 1
    st.markdown(f'<div class="rw-context"><strong>Guided Learning</strong>{lesson.goal}</div>',
                unsafe_allow_html=True)
    st.write(lesson.guide)
    with st.expander("Technical Deep Dive"):
        st.write(lesson.technical)
        if number in PROJECT_NOTES:
            st.markdown("**In RouteWise**")
            st.write(PROJECT_NOTES[number])
        st.markdown(f"[Inspect the implementation or report]({SOURCE}{lesson.source})")
    with st.container(border=True, key="rw_panel_lab_activity"):
        activity(ACTIVITIES[index])
    st.markdown(f"**Key takeaway** · {lesson.takeaway}")
    with st.expander("Related research and methodology"):
        links([name for name, numbers in RELATED.items() if number in numbers])
    previous, following = st.columns(2)
    previous.button("Previous chapter" if index else CURRICULUM, on_click=navigate,
                    args=(CHAPTERS[index-1] if index else CURRICULUM,))
    following.button("Next chapter" if number < len(CHAPTERS) else OVERVIEW, on_click=navigate,
                     args=(CHAPTERS[number] if number < len(CHAPTERS) else OVERVIEW,))


def dashboard():
    st.subheader(RESEARCH)
    st.caption("Versioned RouteWise results · generated shipment outcomes and separate tariff checks. "
               "Operational accuracy requires independent real-world validation.")
    research()
    st.markdown(f"[Project evidence and reproduction]({SOURCE}MACHINE_LEARNING_LAB.md)")


views = {
    predicts.TITLE: predicts.render,
    WORKFLOW_TAB: prediction_workflow.render,
    RESEARCH: dashboard,
    ROUTING: routing_research.render,
    SIMULATION: us_simulation_lab.render,
    INDUSTRY: industry_research,
    METHODS: methodology,
}
menu = [OVERVIEW, CURRICULUM, *views, *CHAPTERS]
st.title("Machine Learning Lab")
# Recover older sessions and consume dashboard links once, before creating the widget.
if "lab_complete" in st.session_state:
    del st.session_state["lab_complete"]
    for i in range(len(CHAPTERS)):
        st.session_state.pop(f"lab_answer_{i}", None)
destination = st.session_state.pop("lab_destination", None)
if destination in menu:
    navigate(destination)
elif st.session_state.get("lab_menu") not in menu:
    saved = st.session_state.get("lab_location")
    navigate(saved if saved in menu else OVERVIEW)
location = st.selectbox("Lab section", menu, key="lab_menu", on_change=remember)
if location == OVERVIEW:
    overview()
elif location == CURRICULUM:
    curriculum()
elif location in views:
    activity(views[location])
    with st.expander("Related chapters", expanded=location == WORKFLOW_TAB):
        links([CHAPTERS[n - 1] for n in RELATED[location]])
else:
    chapter(CHAPTERS.index(location))
