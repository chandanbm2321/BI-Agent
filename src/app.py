"""BI Agent app: ask questions in plain English (SQL, Policy RAG, Review RAG, or Hybrid),
or browse the verified SQL queries.

Run from the project root with the virtual environment active:
    python -m streamlit run src/app.py
"""
import logging
import re
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

import db
import llm
import router_agent
import text_to_sql

logging.getLogger("sqlglot").setLevel(logging.ERROR)

ROOT = Path(__file__).resolve().parent.parent
QUERY_FILE = ROOT / "sql" / "02_core_queries.sql"

ROUTE_LABELS = {
    "sql": "SQL",
    "policy_rag": "Policy RAG (pgvector)",
    "review_rag": "Review RAG (pgvector)",
    "hybrid": "Hybrid: SQL + RAG",
    "clarify": "Clarification",
    "cannot_answer": "Refused / Out of scope",
}

st.set_page_config(page_title="BI Agent", layout="wide")


@st.cache_data
def load_queries():
    """Read sql/02_core_queries.sql and split it into separate queries."""
    text = QUERY_FILE.read_text(encoding="utf-8")
    parts = re.split(r"^-- (Q\d+)\. (.+)$", text, flags=re.MULTILINE)
    return [{"id": parts[i], "title": parts[i + 1].strip(), "sql": parts[i + 2].strip()}
            for i in range(1, len(parts), 3)]


@st.cache_data(show_spinner="Running query...")
def cached_run(sql: str) -> pd.DataFrame:
    return db.run_query(sql)


def pick_columns(df: pd.DataFrame):
    """Choose x axis, colour column and chart type from the shape of the result."""
    numeric = [c for c in df.select_dtypes("number").columns if c != "rank_in_category"]
    text_cols = [c for c in df.columns if c not in numeric and c not in ("month", "rank_in_category")]
    if "month" in df.columns:
        x, kind = "month", "line"
    elif "product_name" in df.columns:
        x, kind = "product_name", "bar"
    elif text_cols:
        x, kind = text_cols[0], "bar"
    else:
        return None
    color = next((c for c in ("region", "category") if c in df.columns and c != x), None)
    return x, color, kind, numeric


def show_chart(df: pd.DataFrame, key: str):
    choice = pick_columns(df)
    if choice is None or len(df) < 2:
        return
    x, color, kind, numeric = choice
    if not numeric:
        return
    y = st.selectbox("Value to chart", numeric, index=len(numeric) - 1, key=f"y_{key}")
    if kind == "line":
        fig = px.line(df, x=x, y=y, color=color, markers=True)
    else:
        fig = px.bar(df, x=x, y=y, color=color, barmode="group")
    fig.update_layout(margin=dict(l=10, r=10, t=30, b=10))
    st.plotly_chart(fig, width="stretch", key=f"chart_{key}")


def format_number(name: str, value) -> str:
    """Format one number for a metric card, based on the column name."""
    if pd.isna(value):
        return "n/a"
    is_whole = float(value) == int(value)
    if name.endswith("_inr"):
        return f"\u20b9{value:,.0f}" if is_whole else f"\u20b9{value:,.2f}"
    if name.endswith("_pct"):
        return f"{value:,.2f}%"
    return f"{value:,.0f}" if is_whole else f"{value:,.2f}"


def show_metrics(df: pd.DataFrame):
    cols = st.columns(len(df.columns))
    for col, name in zip(cols, df.columns):
        col.metric(name.replace("_", " "), format_number(name, df.iloc[0][name]))


def show_result_table(df: pd.DataFrame, key: str):
    df = df.copy()
    if "month" in df.columns:
        df["month"] = pd.to_datetime(df["month"])
    all_numeric = all(pd.api.types.is_numeric_dtype(df[c]) for c in df.columns)
    if len(df) == 1 and all_numeric:
        show_metrics(df)
    elif len(df) > 1:
        show_chart(df, key)
    st.dataframe(df, width="stretch", hide_index=True)
    st.caption(f"{len(df)} row{'s' if len(df) != 1 else ''}")


def show_policy_evidence(policy_hits: list):
    if not policy_hits:
        return
    with st.expander(f"Policy sources ({len(policy_hits)})", expanded=True):
        for i, hit in enumerate(policy_hits, 1):
            st.markdown(
                f"**{i}. `{hit['doc_name']}` :: {hit['section_heading']}** "
                f"(similarity `{hit['score']:.4f}`)"
            )
            st.write(hit["chunk_text"])


def show_review_evidence(review_out: dict | None):
    if not review_out or not review_out.get("results"):
        return
    total = review_out.get("total_matching_reviews", 0)
    unique = review_out.get("unique_texts_searched", 0)
    filters = review_out.get("filters") or {}
    with st.expander(f"Customer review evidence ({len(review_out['results'])} shown)", expanded=True):
        filter_text = ", ".join(f"{k}={v}" for k, v in filters.items()) if filters else "none"
        st.caption(
            f"SQL filters: {filter_text} | Matched {total:,} reviews "
            f"({unique:,} distinct indexed texts searched via pgvector)."
        )
        for i, hit in enumerate(review_out["results"], 1):
            prods = ", ".join(hit.get("products", [])[:3])
            st.markdown(
                f"**{i}.** similarity `{hit['score']:.4f}` | count `{hit['review_count']}` | "
                f"avg rating `{hit['avg_rating']}` | products: *{prods}*"
            )
            st.write(hit["review_text"])


def ask_tab():
    st.caption(
        f"Ask business, policy, or customer-feedback questions in plain English. "
        f"SQL runs read-only after validation; policy & review search uses PostgreSQL + pgvector. "
        f"Models: `{llm.model_name()}` / `{llm.embedding_model_name()}`."
    )
    with st.form("ask_form"):
        question = st.text_area(
            "Your question",
            placeholder="Did late deliveries increase in South India in October 2025, and what are customers saying?",
            height=90)
        col1, col2 = st.columns(2)
        with col1:
            mode = st.radio(
                "Mode",
                ["Auto (SQL + RAG)", "SQL only"],
                horizontal=True,
            )
        with col2:
            explain = st.checkbox("Write a short explanation (uses one extra request)", value=True)
        submitted = st.form_submit_button("Ask")

    if submitted:
        with st.spinner("Thinking..."):
            if mode == "SQL only":
                res = text_to_sql.answer_question(question, explain=explain)
                res.setdefault("route", "sql")
                res.setdefault("policy_hits", [])
                res.setdefault("review_out", None)
                st.session_state["answer"] = res
            else:
                st.session_state["answer"] = router_agent.answer_question(question, explain=explain)

    answer = st.session_state.get("answer")
    if answer is None:
        st.info(
            "Try:\n"
            "- **SQL:** *Which region had the biggest month-on-month revenue drop in 2025?*\n"
            "- **Policy RAG:** *What is the return window and refund fee for change-of-mind returns?*\n"
            "- **Review RAG:** *What do customers complain about for deliveries in South India in October 2025?*\n"
            "- **Hybrid:** *Did late deliveries increase in South India in October 2025, and what do reviews say?*"
        )
        return

    route = answer.get("route", "sql")
    st.markdown(f"**Question:** {answer['question']}")
    st.caption(f"Route: **{ROUTE_LABELS.get(route, route)}**")

    status = answer["status"]
    if status == "clarify":
        st.warning(f"I need a little more detail: {answer['message']}")
        return
    if status == "cannot_answer":
        st.warning(f"I can't answer that from this data: {answer['message']}")
        return
    if status == "error":
        st.error(answer["message"] or "Something went wrong.")
        return

    if answer.get("assumptions"):
        st.info(f"Assumption: {answer['assumptions']}")
    if answer.get("explanation"):
        st.success(answer["explanation"])

    if answer.get("sql"):
        with st.expander("Show the SQL that was run", expanded=False):
            st.code(answer["sql"], language="sql")
            st.caption(f"Attempts: {answer.get('attempts', 1)}. The query was checked for safety and ran read-only.")
        df = answer.get("df")
        if df is not None:
            if df.empty:
                st.write("The query ran but returned no rows.")
            else:
                show_result_table(df, key="ask")

    show_policy_evidence(answer.get("policy_hits") or [])
    show_review_evidence(answer.get("review_out"))


def explorer_tab():
    st.caption("Verified SQL queries on the synthetic Indian e-commerce data. No AI involved.")
    queries = load_queries()
    labels = [f"{q['id']}. {q['title']}" for q in queries]
    selected = st.selectbox("Choose a query", labels)
    query = queries[labels.index(selected)]

    with st.expander("Show the SQL"):
        st.code(query["sql"], language="sql")
    try:
        result = cached_run(query["sql"])
    except Exception as exc:
        st.error("The query failed. Check that PostgreSQL is running and your .env file is correct.")
        st.code(str(exc))
        return
    show_result_table(result, key="explorer")


st.title("BI Agent")
tab_ask, tab_explore = st.tabs(["Ask a question", "Verified queries"])
with tab_ask:
    ask_tab()
with tab_explore:
    explorer_tab()
