"""Create the tables in PostgreSQL and load the CSV files from data/.

Run from the project root with the virtual environment active:
    python src/load_data.py
Re-running it drops and recreates every table, so it is safe to repeat.
"""
import os
from pathlib import Path

import pandas as pd
from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"

load_dotenv(ROOT / ".env")

url = URL.create(
    "postgresql+psycopg",
    username=os.environ["DB_USER"],
    password=os.environ["DB_PASSWORD"],
    host=os.environ.get("DB_HOST", "localhost"),
    port=int(os.environ.get("DB_PORT", "5432")),
    database=os.environ["DB_NAME"],
)
engine = create_engine(url)

LOAD_ORDER = [
    ("customers", ["signup_date"]),
    ("products", []),
    ("orders", ["order_date"]),
    ("order_items", []),
    ("payments", []),
    ("deliveries", ["promised_date", "delivered_date"]),
    ("returns", ["return_date"]),
    ("reviews", ["review_date"]),
]


def create_schema():
    sql = (ROOT / "sql" / "01_schema.sql").read_text(encoding="utf-8")
    statements = [s.strip() for s in sql.split(";") if s.strip()]
    with engine.begin() as conn:
        for statement in statements:
            conn.execute(text(statement))
    print("Schema created.")


def load_tables():
    for table, date_cols in LOAD_ORDER:
        df = pd.read_csv(DATA_DIR / f"{table}.csv", parse_dates=date_cols)
        df.to_sql(table, engine, if_exists="append", index=False, method="multi", chunksize=2000)
        print(f"Loaded {table:12s} {len(df):>8,} rows")


def show_counts():
    print("\nRow counts in PostgreSQL:")
    with engine.connect() as conn:
        for table, _ in LOAD_ORDER:
            count = conn.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar()
            print(f"  {table:12s} {count:>8,}")


if __name__ == "__main__":
    create_schema()
    load_tables()
    show_counts()
