from __future__ import annotations

import json
from typing import Any

import pandas as pd
import plotly.express as px
import streamlit as st

from college_explorer.db import mongo_client, query_dataframe, query_scalar
from college_explorer.config import SETTINGS
from college_explorer.queries import (
    LOOKUPS,
    Q1_AFFORDABLE_COLLEGES,
    Q2_PRICE_BANDS,
    Q3_HISTORY,
    Q4_PROGRAM_SEARCH,
    Q5_MISSINGNESS,
    Q6_BALANCED_MATCH,
)


st.set_page_config(
    page_title="College Cost & Outcomes Explorer",
    page_icon="🎓",
    layout="wide",
    initial_sidebar_state="collapsed",
)

st.markdown(
    """
    <style>
    .block-container {padding-top: 1.6rem; padding-bottom: 3rem;}
    [data-testid="stMetric"] {background: #f5f7fb; border: 1px solid #e4e9f2; padding: 0.8rem; border-radius: 0.7rem;}
    .source-note {color: #5b6473; font-size: 0.88rem;}
    </style>
    """,
    unsafe_allow_html=True,
)


@st.cache_data(ttl=300)
def cached_query(sql: str, params: tuple[Any, ...] = ()) -> pd.DataFrame:
    return query_dataframe(sql, params)


def lookup_list(name: str, column: str) -> list[Any]:
    frame = cached_query(LOOKUPS[name])
    return frame[column].dropna().tolist() if column in frame else []


def money_column(frame: pd.DataFrame, column: str) -> pd.DataFrame:
    if column in frame:
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    return frame



try:
    states = lookup_list("states", "state")
    years = lookup_list("years", "data_year")
    controls = lookup_list("controls", "control_name")
    bands = cached_query(LOOKUPS["income_bands"])["income_band"].tolist()
    institutions = cached_query(LOOKUPS["institutions"])
except Exception as exc:
    st.error("The application cannot reach MySQL yet.")
    st.code(str(exc))
    st.info("From the project folder run: docker compose up --build. Wait until the loader completes, then refresh.")
    st.stop()


st.title("College Cost & Student Outcomes Explorer")
institution_count = query_scalar("SELECT COUNT(*) FROM institutions")


find_tab, compare_tab, program_tab, quality_tab = st.tabs(
    ["1. Find colleges", "2. Compare colleges", "3. Explore programs", "4. Data quality"]
)


with find_tab:
    st.subheader("Find colleges that match cost and outcome preferences")
    left, middle, right = st.columns(3)
    with left:
        find_state = st.selectbox("State", states, index=states.index("CA") if "CA" in states else 0)
        find_year = st.selectbox("Reporting year", years, index=0)
    with middle:
        control_index = controls.index("Public") if "Public" in controls else 0
        find_control = st.selectbox("Institution control", controls, index=control_index)
        find_band = st.selectbox("Family income band", bands, index=0)
    with right:
        budget = st.number_input("Maximum reported net price ($)", 0, 100000, 30000, 1000)
        result_limit = st.slider("Maximum results", 5, 100, 25, 5)

    affordability, balanced = st.columns(2)
    with affordability:
        if st.button("Affordable search", type="primary", use_container_width=True):
            result = cached_query(
                Q1_AFFORDABLE_COLLEGES,
                (find_state, find_year, find_control, find_band, budget, result_limit),
            )
            result = money_column(money_column(result, "net_price"), "completion_rate_pct")
            st.session_state["find_result"] = result
    with balanced:
        min_completion = st.number_input("Minimum completion rate (%)", 0, 100, 50, 5)
        if st.button("Cost + completion search", use_container_width=True):
            result = cached_query(
                Q6_BALANCED_MATCH,
                (find_state, find_year, find_band, budget, min_completion / 100, result_limit),
            )
            result = money_column(money_column(result, "net_price"), "completion_rate_pct")
            st.session_state["find_result"] = result

    if "find_result" in st.session_state:
        result = st.session_state["find_result"]
        if result.empty:
            st.warning("No rows matched. Increase the budget, reduce the completion threshold, or choose another year.")
        else:
            st.dataframe(result, hide_index=True, use_container_width=True)
            chart = px.bar(
                result.head(20),
                x="institution_name",
                y="net_price",
                color="completion_rate_pct",
                labels={"institution_name": "Institution", "net_price": "Reported net price ($)", "completion_rate_pct": "Completion %"},
            )
            chart.update_layout(xaxis_tickangle=-35, height=480)
            st.plotly_chart(chart, use_container_width=True)


with compare_tab:
    st.subheader("Compare income-band prices and historical measures")
    institution_options = {
        f"{row.institution_name} ({row.state}, UNITID {row.unitid})": row.unitid
        for row in institutions.itertuples(index=False)
    }
    selected_labels = st.multiselect(
        "Choose up to five institutions",
        list(institution_options),
        max_selections=5,
        placeholder="Start typing a college name",
    )
    compare_year = st.selectbox("Price-band year", years, index=0, key="compare_year")
    history_band = st.selectbox("History income band", bands, index=1 if len(bands) > 1 else 0)
    if selected_labels:
        selected_ids = [institution_options[label] for label in selected_labels]
        price_frames = [cached_query(Q2_PRICE_BANDS, (unitid, compare_year)) for unitid in selected_ids]
        price_data = pd.concat(price_frames, ignore_index=True) if price_frames else pd.DataFrame()
        st.dataframe(money_column(price_data, "net_price"), hide_index=True, use_container_width=True)
        if not price_data.empty:
            fig = px.bar(
                price_data,
                x="income_band",
                y="net_price",
                color="institution_name",
                barmode="group",
                labels={"income_band": "Family income band", "net_price": "Reported net price ($)"},
            )
            st.plotly_chart(fig, use_container_width=True)

        history_frames = [cached_query(Q3_HISTORY, (history_band, unitid)) for unitid in selected_ids]
        history = pd.concat(history_frames, ignore_index=True) if history_frames else pd.DataFrame()
        for numeric_column in ("net_price", "pell_share_pct", "admission_rate_pct", "completion_rate_pct"):
            history = money_column(history, numeric_column)
        st.dataframe(money_column(history, "net_price"), hide_index=True, use_container_width=True)
        if not history.empty:
            history_fig = px.line(
                history,
                x="data_year",
                y="net_price",
                color="institution_name",
                markers=True,
                labels={"data_year": "Year", "net_price": "Reported net price ($)"},
            )
            st.plotly_chart(history_fig, use_container_width=True)
    else:
        st.info("Select at least one institution to compare prices and history.")


with program_tab:
    st.subheader("Explore academic programs, debt, and earnings")
    credentials = cached_query(LOOKUPS["credentials"])
    credential_map = {"All credentials": 0}
    credential_map.update(
        {f"{row.credential_name} (level {row.credential_level})": int(row.credential_level) for row in credentials.itertuples(index=False)}
    )
    c1, c2, c3 = st.columns(3)
    with c1:
        program_search = st.text_input("Program Search", value="Computer")
    with c2:
        credential_label = st.selectbox("Credential", list(credential_map))
    with c3:
        program_state = st.selectbox("State", ["ALL", *states])
    if st.button("Program Search", type="primary"):
        clean_search = program_search.strip()
        cip = clean_search.replace(".", "").zfill(4)[:4] if clean_search.replace(".", "").isdigit() else ""
        pattern = f"%{clean_search.lower()}%"
        credential_level = credential_map[credential_label]
        programs = cached_query(
            Q4_PROGRAM_SEARCH,
            (cip, pattern, credential_level, credential_level, program_state, program_state, 200),
        )
        programs = money_column(money_column(programs, "median_debt"), "median_earnings")
        if programs.empty:
            st.warning("No program rows matched. Try CIP4 1101, the word Computer, or All credentials.")
        else:
            st.dataframe(programs, hide_index=True, use_container_width=True)
            chart_data = programs.dropna(subset=["median_earnings"]).head(30)
            if not chart_data.empty:
                fig = px.bar(
                    chart_data,
                    x="institution_name",
                    y="median_earnings",
                    color="credential_name",
                    hover_data=["cip_description", "median_debt"],
                    labels={"institution_name": "Institution", "median_earnings": "Published median earnings ($)"},
                )
                fig.update_layout(xaxis_tickangle=-35, height=500)
                st.plotly_chart(fig, use_container_width=True)


with quality_tab:
    st.subheader("Coverage and the NoSQL comparison")
    quality_year = st.selectbox("Coverage year", years, index=0, key="quality_year")
    missing = money_column(cached_query(Q5_MISSINGNESS, (quality_year,)), "unavailable_pct")
    st.dataframe(missing, hide_index=True, use_container_width=True)
    if not missing.empty:
        coverage_fig = px.bar(
            missing,
            x="income_band",
            y="unavailable_pct",
            color="state",
            barmode="group",
            labels={"income_band": "Income band", "unavailable_pct": "Unavailable (%)"},
        )
        st.plotly_chart(coverage_fig, use_container_width=True)

    st.markdown("#### MySQL versus MongoDB")
    try:
        client = mongo_client()
        collection = client[SETTINGS.mongo_database]["college_profiles"]
        mongo_count = collection.count_documents({})
        mongo_sample = collection.find_one({}, {"_id": 1, "name": 1, "state": 1, "annual_metrics": {"$slice": -1}, "programs": {"$slice": 3}})
        client.close()
        m1, m2 = st.columns(2)
        with m1:
            st.metric("MySQL institutions", f"{institution_count:,}")
            st.caption("Normalized tables avoid repetition and enforce foreign keys.")
        with m2:
            st.metric("MongoDB embedded profiles", f"{mongo_count:,}")
            st.caption("One document retrieves a college, annual measures, prices, and programs together.")
        with st.expander("See one embedded MongoDB profile"):
            st.json(json.loads(json.dumps(mongo_sample, default=str)))
    except Exception as exc:
        st.warning(f"MongoDB comparison is temporarily unavailable: {exc}")


