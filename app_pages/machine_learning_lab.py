"""Standalone, offline learning path. Render only the active lesson."""
from functools import partial

import streamlit as st
from skops.io.exceptions import UntrustedTypesFoundException

from app_pages.lab.explore import cleaning, eda, explorer
from app_pages.lab.metrics import metrics
from app_pages.lab.playground import failures, playground, project, tuning
from app_pages.lab.research import research
from app_pages.lab.workflow import features, flow, splitting, uncertainty
from src.ml_lab.curriculum import LESSONS

ACTIVITIES = (flow, explorer, cleaning, eda, features, splitting, partial(playground, False),
              partial(playground, True), metrics, uncertainty, tuning, failures,
              partial(research, "Severe stress"), partial(features, True), partial(flow, True), project)
OVERVIEW = "Course overview"
RESEARCH = "Research dashboard"
CHAPTERS = [f"{i}. {lesson.title}" for i, lesson in enumerate(LESSONS, 1)]
SOURCE = "https://github.com/sixteenamd/RouteWise-AI/blob/main/"


def navigate(destination):
    st.session_state.lab_location = destination
    st.session_state.lab_menu = destination


def remember():
    st.session_state.lab_location = st.session_state.lab_menu


def check(index, lesson):
    with st.container(border=True, key="rw_panel_lab_quiz"):
        st.markdown("**Knowledge check**")
        answer = st.radio(lesson.question, lesson.choices, index=None, key=f"lab_answer_{index}")
        if answer is None:
            return
        if answer == lesson.choices[lesson.correct]:
            st.session_state.lab_complete.add(index)
            st.success(f"Correct. {lesson.takeaway}")
        else:
            st.info(f"Try again. {lesson.takeaway}")


def overview():
    st.markdown('<section class="rw-decision"><div class="rw-scope">RouteWise AI · BSAN 750</div>'
                '<h2>Can you trust a delivery estimate?</h2>'
                '<p>Start with a parcel, test a forecast and decide when to use it. Work through the course '
                'or open an experiment directly.</p></section>', unsafe_allow_html=True)
    st.button("Start learning" if not completed else "Continue learning", type="primary",
              on_click=navigate, args=(next((title for i, title in enumerate(CHAPTERS) if i not in completed), RESEARCH),))
    for pair in (0, 2):
        for column, index in zip(st.columns(2), (pair, pair + 1)):
            with column.container(border=True, key=f"rw_panel_lab_unit_{index}"):
                st.markdown("**" + ("Understand the problem", "Build a model", "Challenge the results",
                                    "Make a decision")[index] + "**")
                for i in range(index * 4, index * 4 + 4):
                    st.button(("✓ " if i in completed else "") + CHAPTERS[i], key=f"lab_open_{i}",
                              on_click=navigate, args=(CHAPTERS[i],), use_container_width=True)
    st.caption("Project examples use synthetic outcomes. Additional algorithms and practice exercises are "
               "supplemental course material. Progress is local to this session.")
    st.button("Open research dashboard", on_click=navigate, args=(RESEARCH,))


def activity(render):
    try:
        render()
    except (OSError, ValueError, ArithmeticError, UntrustedTypesFoundException):
        st.warning("This activity could not run with the available data. Check the selected inputs or restore "
                   "the reviewed reference files. Other lessons remain available.")


st.title("Machine Learning Lab")
completed = st.session_state.setdefault("lab_complete", set())
menu = [OVERVIEW, *CHAPTERS, RESEARCH]
location = st.selectbox("Curriculum", menu, index=menu.index(st.session_state.get("lab_location", OVERVIEW)),
                        key="lab_menu", on_change=remember)
progress = st.empty()
if location == OVERVIEW:
    overview()
elif location == RESEARCH:
    st.subheader(RESEARCH)
    st.caption("Versioned RouteWise results · generated shipment outcomes and separate tariff checks. "
               "Operational accuracy requires independent real-world validation.")
    activity(research)
    st.markdown(f"[Project evidence and reproduction]({SOURCE}MACHINE_LEARNING_LAB.md)")
else:
    index = CHAPTERS.index(location)
    lesson = LESSONS[index]
    st.markdown(f'<div class="rw-context"><strong>Guided Learning</strong>{lesson.goal}</div>',
                unsafe_allow_html=True)
    st.write(lesson.guide)
    with st.expander("Technical Deep Dive"):
        st.write(lesson.technical)
        st.markdown(f"[Inspect the implementation or report]({SOURCE}{lesson.source})")
    with st.container(border=True, key="rw_panel_lab_activity"):
        activity(ACTIVITIES[index])
    check(index, lesson)
    previous, following = st.columns(2)
    previous.button("Previous lesson" if index else OVERVIEW, on_click=navigate, args=(menu[index],))
    following.button(f"Next · {menu[index+2]}", on_click=navigate, args=(menu[index+2],))
progress.progress(len(completed) / len(LESSONS), text=f"{len(completed)} of {len(LESSONS)} knowledge checks passed this session")
