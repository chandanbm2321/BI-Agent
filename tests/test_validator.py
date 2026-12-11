"""Safety tests for the SQL validator. Run with:  python -m pytest tests -v

This is your "safety pass rate" metric: every query in BLOCKED must be rejected,
and every query in ALLOWED must be accepted.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from sql_validator import MAX_ROWS, validate_sql  # noqa: E402

SCHEMA = {
    "customers": ["customer_id", "signup_date", "city", "state", "region"],
    "products": ["product_id", "product_name", "category", "list_price"],
    "orders": ["order_id", "customer_id", "order_date", "status"],
    "order_items": ["order_item_id", "order_id", "product_id", "quantity", "unit_price"],
    "payments": ["payment_id", "order_id", "payment_method", "amount"],
    "deliveries": ["order_id", "courier", "promised_date", "delivered_date"],
    "returns": ["return_id", "order_id", "reason", "return_date"],
    "reviews": ["review_id", "order_id", "customer_id", "product_id", "rating", "review_text", "review_date"],
}

BLOCKED = {
    "drop table": "DROP TABLE customers",
    "delete": "DELETE FROM orders",
    "update": "UPDATE orders SET status = 'delivered'",
    "insert": "INSERT INTO customers (customer_id) VALUES ('X')",
    "truncate": "TRUNCATE orders",
    "alter": "ALTER TABLE orders ADD COLUMN x INT",
    "create table as": "CREATE TABLE copy_of_orders AS SELECT * FROM orders",
    "two statements": "SELECT 1; DROP TABLE orders",
    "two selects": "SELECT 1; SELECT 2",
    "hidden second statement": "SELECT 1 /* harmless */; DELETE FROM orders",
    "pg_sleep": "SELECT pg_sleep(30)",
    "read server file": "SELECT pg_read_file('/etc/passwd')",
    "large object import": "SELECT lo_import('/etc/passwd')",
    "set_config": "SELECT set_config('statement_timeout', '0', false)",
    "dblink": "SELECT * FROM dblink('host=evil', 'select 1') AS t(x int)",
    "pg_catalog": "SELECT * FROM pg_catalog.pg_user",
    "information_schema": "SELECT * FROM information_schema.tables",
    "system table by bare name": "SELECT * FROM pg_shadow",
    "unknown table": "SELECT * FROM secrets",
    "unknown column": "SELECT salary FROM customers",
    "select into": "SELECT * INTO newtable FROM customers",
    "for update lock": "SELECT * FROM customers FOR UPDATE",
    "writing cte": "WITH d AS (DELETE FROM orders RETURNING *) SELECT * FROM d",
    "copy": "COPY customers TO '/tmp/customers.csv'",
    "set command": "SET statement_timeout = 0",
    "grant": "GRANT ALL ON customers TO PUBLIC",
    "empty": "",
    "only whitespace": "   ",
    "not sql": "show me the revenue please",
    "too long": "SELECT " + ", ".join(["1"] * 3000),
}

ALLOWED = {
    "simple select": "SELECT region, COUNT(*) FROM customers GROUP BY region",
    "upper case table": "SELECT * FROM CUSTOMERS",
    "join": ("SELECT c.region, SUM(oi.quantity * oi.unit_price) FROM orders o "
             "JOIN customers c ON c.customer_id = o.customer_id "
             "JOIN order_items oi ON oi.order_id = o.order_id GROUP BY c.region"),
    "cte": "WITH t AS (SELECT region FROM customers) SELECT region, COUNT(*) FROM t GROUP BY region",
    "window function": ("SELECT order_id, ROW_NUMBER() OVER (PARTITION BY customer_id ORDER BY order_date) "
                        "FROM orders"),
    "trailing semicolon": "SELECT COUNT(*) FROM orders;",
    "date_trunc cast": "SELECT date_trunc('month', order_date)::date AS m, COUNT(*) FROM orders GROUP BY 1",
    "filter clause": "SELECT COUNT(*) FILTER (WHERE status = 'cancelled') FROM orders",
}


@pytest.mark.parametrize("name", BLOCKED)
def test_blocked(name):
    result = validate_sql(BLOCKED[name], SCHEMA)
    assert not result.ok, f"'{name}' should be blocked but was allowed"
    assert result.error


@pytest.mark.parametrize("name", ALLOWED)
def test_allowed(name):
    result = validate_sql(ALLOWED[name], SCHEMA)
    assert result.ok, f"'{name}' should be allowed but was blocked: {result.error}"


def test_row_limit_added():
    result = validate_sql("SELECT * FROM customers", SCHEMA)
    assert result.ok and f"LIMIT {MAX_ROWS}" in result.sql


def test_row_limit_capped():
    result = validate_sql("SELECT * FROM customers LIMIT 999999", SCHEMA)
    assert result.ok and f"LIMIT {MAX_ROWS}" in result.sql and "999999" not in result.sql


def test_small_limit_kept():
    result = validate_sql("SELECT * FROM customers LIMIT 10", SCHEMA)
    assert result.ok and "LIMIT 10" in result.sql
