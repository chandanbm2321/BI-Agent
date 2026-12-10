"""Query Explorer: pick a verified SQL query, see the result table and a chart.

Run from the project root with the virtual environment active:
    python -m streamlit run src/app.py
"""
import re
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

import db

ROOT = Path(__file__).resolve().parent.parent
QUERY_FILE = ROOT / "sql" / "02_core_queries.sql"

st.set_page_config(page_title="BI Agent: Query Explorer", layout="wide")


@st.cache_data
def load_queries():
    """Read sql/02_core_queries.sql and split it into separate queries."""
    text = QUERY_FILE.read_text(encoding="utf-8")
    parts = re.split(r"^-- (Q\d+)\. (.+)$", text, flags=re.MULTILINE)
    queries = []
    for i in range(1, len(parts), 3):
        queries.append({"id": parts[i], "title": parts[i + 1].strip(), "sql": parts[i + 2].strip()})
    return queries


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


def show_chart(df: pd.DataFrame):
    choice = pick_columns(df)
    if choice is None or len(df) < 2:
        return
    x, color, kind, numeric = choice
    if not numeric:
        return
    y = st.selectbox("Value to chart", numeric, index=len(numeric) - 1)
    if kind == "line":
        fig = px.line(df, x=x, y=y, color=color, markers=True)
    else:
        fig = px.bar(df, x=x, y=y, color=color, barmode="group")
    fig.update_layout(margin=dict(l=10, r=10, t=30, b=10))
    st.plotly_chart(fig, width="stretch")


def show_metrics(df: pd.DataFrame):
    cols = st.columns(len(df.columns))
    for col, name in zip(cols, df.columns):
        value = df.iloc[0][name]
        label = name.replace("_", " ")
        if name.endswith("_inr"):
            col.metric(label, f"\u20b9{value:,.0f}" if value > 1000 else f"\u20b9{value:,.2f}")
        else:
            col.metric(label, f"{value:,.0f}")


st.title("BI Agent: Query Explorer")
st.caption("Stage 1: verified SQL queries on the synthetic Indian e-commerce data. No AI yet.")

queries = load_queries()
labels = [f"{q['id']}. {q['title']}" for q in queries]
selected = st.sidebar.selectbox("Choose a query", labels)
query = queries[labels.index(selected)]

st.subheader(selected)
with st.expander("Show the SQL"):
    st.code(query["sql"], language="sql")

try:
    result = cached_run(query["sql"])
except Exception as exc:
    st.error("The query failed. Check that PostgreSQL is running and your .env file is correct.")
    st.code(str(exc))
    st.stop()

if "month" in result.columns:
    result["month"] = pd.to_datetime(result["month"])

if len(result) == 1:
    show_metrics(result)
else:
    show_chart(result)
st.dataframe(result, width="stretch", hide_index=True)
st.caption(f"{len(result)} rows")
