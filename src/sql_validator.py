"""SQL safety validator.

The LLM is never trusted to keep SQL safe. Every generated query is parsed here
and must pass ALL of these checks before it can run:

  1. Exactly one statement, and it must be a SELECT (a WITH ... SELECT is fine).
  2. No data-changing or schema-changing statements anywhere inside it.
  3. Only tables from our own schema (or the query's own CTEs). No system catalogs.
  4. Only columns that really exist in those tables.
  5. Only functions that are known to be harmless (no pg_sleep, file access, etc.).
  6. A row limit is always enforced.

This is one layer. The database connection is also read-only with a timeout (db.py).
"""
from __future__ import annotations

from dataclasses import dataclass

import sqlglot
from sqlglot import exp
from sqlglot.errors import OptimizeError, ParseError, SqlglotError
from sqlglot.optimizer.qualify import qualify

MAX_ROWS = 1000
MAX_SQL_CHARS = 4000

# Functions sqlglot does not recognise itself are only allowed if listed here.
ALLOWED_ANONYMOUS_FUNCTIONS = {
    "to_char", "date_part", "age", "string_agg", "initcap",
    "stddev", "stddev_samp", "stddev_pop", "variance", "corr",
    "percentile_cont", "percentile_disc", "mode",
}

_FORBIDDEN_NAMES = [
    "Insert", "Update", "Delete", "Drop", "Create", "Alter", "AlterTable", "Command",
    "Merge", "Copy", "TruncateTable", "Grant", "Set", "Use", "Into", "Lock",
    "Transaction", "Commit", "Rollback", "Pragma", "Show", "Analyze", "Kill", "Declare",
]
FORBIDDEN_NODES = tuple(getattr(exp, n) for n in _FORBIDDEN_NAMES if hasattr(exp, n))


@dataclass
class ValidationResult:
    ok: bool
    sql: str | None = None      # the cleaned query, with the row limit applied
    error: str | None = None    # a short reason, safe to show to the user and the LLM


def _fail(message: str) -> ValidationResult:
    return ValidationResult(ok=False, error=message)


def validate_sql(sql: str, schema: dict[str, list[str]]) -> ValidationResult:
    """Check one SQL string. `schema` maps each table name to its list of column names."""
    if not sql or not sql.strip():
        return _fail("The query is empty.")
    if len(sql) > MAX_SQL_CHARS:
        return _fail(f"The query is too long (limit {MAX_SQL_CHARS} characters).")

    try:
        statements = [s for s in sqlglot.parse(sql, read="postgres") if s is not None]
    except (ParseError, SqlglotError) as exc:
        return _fail(f"The query is not valid PostgreSQL: {str(exc).splitlines()[0][:200]}")

    if len(statements) != 1:
        return _fail("Only a single SQL statement is allowed.")
    tree = statements[0]

    if not isinstance(tree, (exp.Select, exp.Union, exp.Except, exp.Intersect)):
        return _fail("Only SELECT queries are allowed.")

    for node in tree.walk():
        if isinstance(node, FORBIDDEN_NODES):
            return _fail(f"{type(node).__name__.upper()} operations are not allowed. Read-only SELECT queries only.")

    allowed_tables = {t.lower() for t in schema}
    cte_names = {cte.alias_or_name.lower() for cte in tree.find_all(exp.CTE)}
    for table in tree.find_all(exp.Table):
        if table.args.get("db") or table.args.get("catalog"):
            return _fail("Schema-qualified tables (such as pg_catalog.x) are not allowed.")
        name = table.name.lower()
        if not name:
            return _fail("Table-valued functions are not allowed.")
        if name not in allowed_tables and name not in cte_names:
            return _fail(f"Unknown table: {name}. Available tables: {', '.join(sorted(allowed_tables))}.")

    for fn in tree.find_all(exp.Anonymous):
        if fn.name.lower() not in ALLOWED_ANONYMOUS_FUNCTIONS:
            return _fail(f"The function {fn.name}() is not allowed.")

    try:
        typed_schema = {t: {c: "TEXT" for c in cols} for t, cols in schema.items()}
        qualify(tree.copy(), schema=typed_schema, dialect="postgres", validate_qualify_columns=True)
    except OptimizeError as exc:
        return _fail(f"Invalid column or table reference: {str(exc)[:200]}")
    except SqlglotError as exc:
        return _fail(f"Could not check the query: {str(exc)[:200]}")

    limit = tree.args.get("limit")
    if limit is None:
        tree = tree.limit(MAX_ROWS)
    else:
        value = limit.expression
        if isinstance(value, exp.Literal) and value.is_int and int(value.name) > MAX_ROWS:
            tree = tree.limit(MAX_ROWS)

    return ValidationResult(ok=True, sql=tree.sql(dialect="postgres", pretty=True))
