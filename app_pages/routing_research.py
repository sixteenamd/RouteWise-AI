"""Render the reviewed, offline route-research bundle when available."""

import json
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

BUNDLE = Path(__file__).resolve().parents[1] / "models/us_routing/research.json"
METHODS = {"nearest": "Nearest neighbor", "zone_aware": "Zone-aware heuristic",
           "learned": "Trained ranking model"}


def render():
    st.header("U.S. Last-Mile Routing Research")
    st.write(
        "This historical research demonstration compares precomputed stop sequences "
        "for multi-stop Amazon routes. Selecting an example swaps saved results. "
        "This is not an on-demand route optimizer."
    )
    st.write("The ranker learns which stop might follow another. Route optimization would require an "
             "objective such as minimizing travel time and evidence about travel between stops. "
             "A closer match to a historical sequence alone cannot show that the route was more efficient.")
    st.caption("The dashboard’s estimated carrier network map is independent of these stop sequences. "
               "This research does not estimate parcel delivery dates, delay probabilities, carrier rates, or actual travel time.")
    try:
        result = json.loads(BUNDLE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        st.info("The reviewed U.S. routing research bundle is unavailable.")
        return
    if result.get("schema_version") != 1:
        st.info("This routing bundle version is unsupported.")
        return

    evaluation = result["evaluation"]["all"]
    st.caption(f"Official evaluation inputs · {evaluation['routes']:,} matched historical routes · Model {result['model_id']}")
    st.dataframe(pd.DataFrame([
        {"Method": METHODS[method], "Kendall tau": round(metrics["kendall_tau"], 4),
         "Directed edge match": f"{metrics['edge_agreement']:.2%}"}
        for method, metrics in evaluation["methods"].items()
    ]), hide_index=True)
    st.caption("Kendall tau is the primary whole-sequence metric. Directed edge match compares consecutive stop pairs.")
    scores = evaluation["methods"]
    if scores["learned"]["kendall_tau"] < min(scores[name]["kendall_tau"] for name in ("nearest", "zone_aware")):
        st.info("The trained ranker scored lower than both heuristics on whole-sequence Kendall tau.")
    st.caption("Higher scores mean closer agreement with historical stop order. The comparison provides no evidence of faster routes.")

    examples = {example["name"]: example for example in result["examples"]}
    example = examples[st.selectbox("Historical route example", list(examples))]
    method = st.selectbox("Precomputed sequence", list(METHODS), index=2, format_func=METHODS.get)
    st.write(f"{example['metro']} · {example['date']} · {len(example['stops']) - 1} delivery stops")
    stops = pd.DataFrame([example["stops"][index] for index in example["sequences"][method]])
    stops["Visit"] = range(len(stops))
    chart = alt.Chart(stops).mark_line(point=True).encode(
        x=alt.X("x_km:Q", title="Approximate east/west km from depot"),
        y=alt.Y("y_km:Q", title="Approximate north/south km from depot"),
        order="Visit:Q", tooltip=["Visit:Q", "stop:N", "x_km:Q", "y_km:Q"],
    )
    st.altair_chart(chart)
    st.caption("Coordinates are obfuscated and rounded. Lines show visit order and do not trace roads.")
    st.dataframe(stops[["Visit", "stop"]], hide_index=True)
    st.markdown(f"[Amazon Last Mile Routing Research Challenge]({result['source_url']}) · CC BY-NC 4.0")
