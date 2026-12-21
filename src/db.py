"""Database connection helper.

Every query runs inside a read-only transaction with a 10-second timeout, so the
app cannot change data and cannot run forever. Later, the LLM-generated SQL will
use this same function, ideally with a dedicated read-only database user as well.
"""
import os
from pathlib import Path
from typing import Any, Mapping

import pandas as pd
import streamlit as st
from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


@st.cache_resource
def get_engine():
    url = URL.create(
        "postgresql+psycopg",
        username=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
        host=os.environ.get("DB_HOST", "localhost"),
        port=int(os.environ.get("DB_PORT", "5432")),
        database=os.environ["DB_NAME"],
    )
    return create_engine(url)


def run_query(sql: str, params: Mapping[str, Any] | None = None) -> pd.DataFrame:
    """Run one read-only SQL query (with optional named parameters) and return a DataFrame."""
    with get_engine().connect() as conn:
        conn.execute(text("SET TRANSACTION READ ONLY"))
        conn.execute(text("SET LOCAL statement_timeout = '10s'"))
        return pd.read_sql_query(text(sql), conn, params=params)
