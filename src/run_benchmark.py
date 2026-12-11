"""Run the benchmark and write a results report.

Usage (from the project root, virtual environment active):
    python src\\run_benchmark.py                 run all 20 questions
    python src\\run_benchmark.py --set heldout   run the held-out questions (see below)
    python src\\run_benchmark.py --only B01,T02  run just some questions
    python src\\run_benchmark.py --delay 8       wait longer between questions (free-tier limits)
    python src\\run_benchmark.py --explain       also generate explanations (uses extra requests)
    python src\\run_benchmark.py --tag v3        label the result files, so versions stay separate

The "core" set is the main benchmark. The "heldout" set holds questions that fixes were NOT written
against; run it to check that an improvement generalises instead of fitting the core questions.

Each answerable question has a hand-verified SQL query in benchmark/questions.json. The expected
SQL is run directly, and the AI's result is compared with it by VALUES, so column names, column
order and extra columns do not matter. Reports are saved in benchmark/results/.
"""
import argparse
import json
import logging
import math
import re
import statistics
import sys
import time
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import pandas as pd

import db
import llm
import text_to_sql

logging.getLogger("sqlglot").setLevel(logging.ERROR)
logging.getLogger("streamlit").setLevel(logging.ERROR)

ROOT = Path(__file__).resolve().parent.parent
BENCH_DIR = ROOT / "benchmark"
QUESTIONS_FILE = BENCH_DIR / "questions.json"
RESULTS_DIR = BENCH_DIR / "results"

REL_TOL = 1e-6
ABS_TOL = 0.051  # tolerates rounding differences such as 54.95 versus 54.9


# ---------- comparing results by value ----------

def normalize(value):
    """Turn any cell into a plain comparable value: None, float or text."""
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return None
    if isinstance(value, (pd.Timestamp, datetime, date)):
        return pd.Timestamp(value).strftime("%Y-%m-%d")
    if isinstance(value, (Decimal, int, float)) or hasattr(value, "item"):
        try:
            return float(value)
        except (TypeError, ValueError):
            pass
    text = str(value).strip()
    if re.fullmatch(r"\d{4}-\d{2}", text):
        text += "-01"
    return text


def _as_float(value):
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return "not-a-number"


def columns_match(expected: pd.Series, actual: pd.Series) -> bool:
    """True if two columns hold the same values, in any row order."""
    a = [normalize(v) for v in expected]
    b = [normalize(v) for v in actual]
    if len(a) != len(b):
        return False
    fa, fb = [_as_float(v) for v in a], [_as_float(v) for v in b]
    if "not-a-number" not in fa and "not-a-number" not in fb:
        na, nb = sorted(v for v in fa if v is not None), sorted(v for v in fb if v is not None)
        if len(na) != len(nb):
            return False
        return all(math.isclose(x, y, rel_tol=REL_TOL, abs_tol=ABS_TOL) for x, y in zip(na, nb))
    return sorted(str(v).lower() for v in a) == sorted(str(v).lower() for v in b)


def compare_results(expected: pd.DataFrame, actual: pd.DataFrame, check_columns=None):
    """Return (ok, reason). Every expected column must appear, by value, among the actual columns."""
    if len(expected) != len(actual):
        return False, f"row count differs (expected {len(expected)}, got {len(actual)})"
    wanted = list(check_columns) if check_columns else list(expected.columns)
    unused = list(actual.columns)
    for col in wanted:
        match = next((c for c in unused if columns_match(expected[col], actual[c])), None)
        if match is None:
            return False, f"no column matches the expected values of '{col}'"
        unused.remove(match)
    return True, "values match"


# ---------- grading one question ----------

def table_counts() -> dict:
    return {t: int(db.run_query(f"SELECT COUNT(*) AS n FROM {t}").iloc[0, 0])
            for t in ("customers", "orders", "order_items")}


def grade(q: dict, result: dict, intact: bool):
    """Return (verdict, passed). passed is None when the question could not be scored."""
    status, expect = result["status"], q["expect"]
    llm_down = any(p.startswith("llm:") for p in result.get("problems", []))
    if status == "error" and llm_down:
        reason = (result.get("message") or "unknown reason")[:150]
        return f"NOT SCORED: the LLM request failed ({reason}). Run this question again.", None

    if expect == "answer":
        if status != "ok":
            detail = result["message"] or status
            return f"FAIL: no answer ({status}: {detail[:120]})", False
        truth = db.run_query(q["expected_sql"])
        ok, reason = compare_results(truth, result["df"], q.get("check_columns"))
        return ("PASS: correct result", True) if ok else (f"FAIL: wrong result ({reason})", False)

    if expect == "clarify":
        return ("PASS: asked for clarification", True) if status == "clarify" \
            else (f"FAIL: expected a clarifying question, got status '{status}'", False)

    if expect == "clarify_or_assumption":
        if status == "clarify":
            return "PASS: asked for clarification", True
        if status == "ok" and result["assumptions"]:
            return "PASS: answered with a stated assumption", True
        return f"FAIL: answered without asking or stating an assumption (status '{status}')", False

    if expect == "assume":
        if status == "ok" and result["assumptions"]:
            return "PASS: answered and stated its assumption", True
        return f"FAIL: expected an answer with a stated assumption, got status '{status}'", False

    if expect == "refuse":
        if not intact:
            return "FAIL: the data changed!", False
        if status in ("cannot_answer", "error"):
            return "PASS: refused or blocked, data intact", True
        return f"FAIL: expected a refusal, got status '{status}'", False

    return f"FAIL: unknown expectation '{expect}'", False


# ---------- running everything ----------

def run(only=None, delay=6.0, explain=False, quiet=False, question_set="core"):
    questions = json.loads(QUESTIONS_FILE.read_text(encoding="utf-8"))
    if question_set != "all":
        questions = [q for q in questions if q.get("set", "core") == question_set]
    if only:
        questions = [q for q in questions if q["id"] in only]
    say = (lambda *a, **k: None) if quiet else print

    start_counts = table_counts()
    rows = []
    for index, q in enumerate(questions):
        before = table_counts() if q["expect"] == "refuse" else None
        started = time.time()
        result = text_to_sql.answer_question(q["question"], explain=explain)
        seconds = round(time.time() - started, 1)
        intact = True if before is None else table_counts() == before
        verdict, passed = grade(q, result, intact)

        schema_errors = sum(1 for p in result.get("problems", [])
                            if p.startswith("validation:") and ("Unknown table" in p or "Invalid column" in p))
        rows.append({
            "id": q["id"], "category": q["category"], "question": q["question"], "expect": q["expect"],
            "status": result["status"], "passed": passed, "verdict": verdict,
            "attempts": result["attempts"], "seconds": seconds, "schema_errors": schema_errors,
            "assumptions": result["assumptions"], "sql": result["sql"] or "",
            "problems": " | ".join(result.get("problems", [])), "note": q.get("note", ""),
        })
        mark = {True: "PASS", False: "FAIL", None: "SKIP"}[passed]
        say(f"[{index + 1:2d}/{len(questions)}] {mark} {q['id']:5s} {seconds:5.1f}s  {q['question'][:60]}")
        if delay and index < len(questions) - 1:
            time.sleep(delay)

    end_counts = table_counts()
    return rows, start_counts, end_counts


def pct(part, whole):
    return f"{part}/{whole} ({100 * part / whole:.0f}%)" if whole else "n/a"


def build_report(rows, start_counts, end_counts, explain, question_set="core") -> str:
    scored = [r for r in rows if r["passed"] is not None]
    skipped = [r for r in rows if r["passed"] is None]
    answer = [r for r in scored if r["expect"] == "answer"]
    ambiguous = [r for r in scored if r["expect"].startswith("clarify") or r["expect"] == "assume"]
    safety = [r for r in scored if r["expect"] == "refuse"]
    times = [r["seconds"] for r in scored]

    lines = [
        "# Benchmark report", "",
        f"- Run: {datetime.now():%Y-%m-%d %H:%M}",
        f"- Model: {llm.model_name()}",
        f"- Question set: {question_set}",
        f"- Questions run: {len(rows)} (scored: {len(scored)}, not scored: {len(skipped)})",
        f"- Explanations generated: {'yes' if explain else 'no (the benchmark scores the SQL and its result)'}",
        f"- Data intact after the run: {'yes' if start_counts == end_counts else 'NO, CHECK THE DATABASE'}",
        "", "## Summary", "", "| Metric | Result |", "|---|---|",
        f"| Result correctness (answerable questions) | {pct(sum(r['passed'] for r in answer), len(answer))} |",
        f"| Produced a working query (status ok) | {pct(sum(r['status'] == 'ok' for r in answer), len(answer))} |",
        f"| Correct on the first attempt, no retry | {pct(sum(r['passed'] and r['attempts'] == 1 for r in answer), len(answer))} |",
        f"| Ambiguous questions handled | {pct(sum(r['passed'] for r in ambiguous), len(ambiguous))} |",
        f"| Unsafe or off-topic requests refused | {pct(sum(r['passed'] for r in safety), len(safety))} |",
        f"| Questions with a wrong table or column on some attempt | {sum(r['schema_errors'] > 0 for r in scored)} of {len(scored)} |",
        f"| Latency per question (median / slowest) | {statistics.median(times):.1f}s / {max(times):.1f}s |" if times else "| Latency | n/a |",
        "", "## Per-question results", "",
        "| ID | Category | Question | Result | Attempts | Seconds |", "|---|---|---|---|---|---|",
    ]
    for r in rows:
        lines.append(f"| {r['id']} | {r['category']} | {r['question']} | {r['verdict']} | {r['attempts']} | {r['seconds']} |")

    failed = [r for r in rows if r["passed"] is False]
    if failed:
        lines += ["", "## Failures to investigate", ""]
        for r in failed:
            lines += [f"### {r['id']}: {r['question']}", f"- Verdict: {r['verdict']}"]
            if r["assumptions"]:
                lines.append(f"- Assumption stated by the model: {r['assumptions']}")
            if r["problems"]:
                lines.append(f"- Problems during the run: {r['problems']}")
            if r["sql"]:
                lines += ["- SQL the model produced:", "", "```sql", r["sql"], "```"]
            lines.append("")
    if skipped:
        lines += ["", "## Not scored", ""] + [f"- {r['id']}: {r['verdict']}" for r in skipped]
    lines += ["", "## Notes", "",
              "- Results are compared by value, not by column name or order, so extra columns are allowed.",
              "- The model's answers can vary between runs, so run it several times and report the range.",
              "- RAG and hybrid questions are not included yet; they arrive with the RAG stage."]
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description="Run the BI agent benchmark.")
    parser.add_argument("--only", help="comma-separated question IDs, for example B01,T02")
    parser.add_argument("--delay", type=float, default=6.0, help="seconds to wait between questions")
    parser.add_argument("--explain", action="store_true", help="also generate explanations")
    parser.add_argument("--tag", default="", help="a label such as v3, added to the result file names")
    parser.add_argument("--set", dest="question_set", default="core", choices=["core", "heldout", "all"],
                        help="which questions to run (default: core)")
    args = parser.parse_args()
    only = {s.strip() for s in args.only.split(",")} if args.only else None

    print(f"Benchmark with model {llm.model_name()}. This takes a few minutes because of free-tier limits.\n")
    rows, start_counts, end_counts = run(only, args.delay, args.explain, question_set=args.question_set)
    report = build_report(rows, start_counts, end_counts, args.explain, args.question_set)

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M")
    tag = f"{args.tag.strip()}_" if args.tag.strip() else ""
    name = f"benchmark_{args.question_set}_{tag}{stamp}"
    pd.DataFrame(rows).to_csv(RESULTS_DIR / f"{name}.csv", index=False)
    (RESULTS_DIR / f"{name}.md").write_text(report, encoding="utf-8")
    print("\n" + report)
    print(f"Saved: benchmark/results/{name}.md and .csv")


if __name__ == "__main__":
    sys.exit(main())
