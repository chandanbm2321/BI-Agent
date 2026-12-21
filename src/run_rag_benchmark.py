"""Evaluate RAG retrieval (policies + reviews) and question routing against benchmark/rag_questions.json.

Measures:
  - Policy retrieval Recall@3, Recall@5, and MRR (doc + section match)
  - Review retrieval theme precision@5 (planted South Oct 2025 delivery-complaint pattern)
  - Router classification accuracy (sql / policy_rag / review_rag / hybrid / cannot_answer)

Usage (from the project root, virtual environment active):
    python src\\run_rag_benchmark.py --only policies
    python src\\run_rag_benchmark.py --only reviews
    python src\\run_rag_benchmark.py --only router --delay 6
    python src\\run_rag_benchmark.py --delay 6
"""
import argparse
import csv
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
QUESTIONS_FILE = ROOT / "benchmark" / "rag_questions.json"
RESULTS_DIR = ROOT / "benchmark" / "results"

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rag_retriever  # noqa: E402
import router_agent  # noqa: E402


def score_policy_hits(hits: list[dict[str, Any]], expected_doc: str, expected_sections: list[str]) -> dict[str, Any]:
    """Return rank (1-based) of first hit matching expected_doc + one expected section, or None."""
    exp_sections = {s.lower() for s in expected_sections}
    rank: int | None = None
    doc_rank: int | None = None
    for idx, h in enumerate(hits, 1):
        same_doc = str(h.get("doc_name", "")).lower() == expected_doc.lower()
        same_sec = str(h.get("section_heading", "")).lower() in exp_sections
        if same_doc and doc_rank is None:
            doc_rank = idx
        if same_doc and same_sec:
            rank = idx
            break
    return {
        "hit_rank": rank,
        "doc_rank": doc_rank,
        "recall_at_3": rank is not None and rank <= 3,
        "recall_at_5": rank is not None and rank <= 5,
        "mrr": (1.0 / rank) if rank is not None else 0.0,
    }


def score_review_hits(hits: list[dict[str, Any]], expected_theme_regex: str) -> dict[str, Any]:
    pattern = re.compile(expected_theme_regex, re.IGNORECASE)
    top = hits[:5]
    matched = sum(1 for h in top if pattern.search(str(h.get("review_text", ""))))
    precision = (matched / len(top)) if top else 0.0
    return {"checked": len(top), "matched": matched, "precision_at_5": round(precision, 4)}


def main() -> None:
    parser = argparse.ArgumentParser(description="Run RAG retrieval and router benchmark.")
    parser.add_argument("--only", choices=("policies", "reviews", "router"), help="Run only one section.")
    parser.add_argument("--delay", type=float, default=6.0, help="Seconds to sleep between LLM calls.")
    parser.add_argument("--tag", default="", help="Optional label appended to output report filenames.")
    args = parser.parse_args()

    data = json.loads(QUESTIONS_FILE.read_text(encoding="utf-8"))
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M")
    suffix = f"_{args.tag}" if args.tag else ""

    rows: list[dict[str, Any]] = []
    md_lines = [f"# RAG Benchmark Report ({stamp}{suffix})", ""]

    # 1. Policy retrieval
    if args.only in (None, "policies"):
        cases = data["policy_retrieval"]
        print(f"Running policy retrieval benchmark ({len(cases)} questions)...")
        rec3 = rec5 = 0
        mrr_sum = 0.0
        for i, case in enumerate(cases, 1):
            hits = rag_retriever.search_policies(case["question"], top_k=5, min_score=0.0)
            scored = score_policy_hits(hits, case["expected_doc"], case["expected_sections"])
            rec3 += int(scored["recall_at_3"])
            rec5 += int(scored["recall_at_5"])
            mrr_sum += scored["mrr"]
            top1 = f"{hits[0]['doc_name']} :: {hits[0]['section_heading']} ({hits[0]['score']:.3f})" if hits else "none"
            print(f"  [{i}/{len(cases)}] {case['id']} rank={scored['hit_rank']} top1={top1}")
            rows.append({
                "suite": "policy_retrieval",
                "id": case["id"],
                "passed": scored["recall_at_3"],
                "expected": f"{case['expected_doc']} :: {case['expected_sections']}",
                "actual": top1,
                "metric": f"rank={scored['hit_rank']}",
            })
            if args.delay > 0 and i < len(cases):
                time.sleep(min(args.delay, 1.5))

        n = len(cases)
        mrr = mrr_sum / n if n else 0.0
        md_lines.extend([
            "## Policy Retrieval",
            f"- Recall@3: **{rec3}/{n} ({100 * rec3 / n:.0f}%)**",
            f"- Recall@5: **{rec5}/{n} ({100 * rec5 / n:.0f}%)**",
            f"- MRR: **{mrr:.3f}**",
            "",
        ])

    # 2. Review retrieval
    if args.only in (None, "reviews"):
        cases = data["review_retrieval"]
        print(f"Running review retrieval benchmark ({len(cases)} questions)...")
        for case in cases:
            out = rag_retriever.search_reviews(case["question"], top_k=5, min_score=0.0, **case["filters"])
            scored = score_review_hits(out["results"], case["expected_theme_regex"])
            passed = scored["precision_at_5"] >= case["min_precision_at_5"]
            print(
                f"  {case['id']} precision@5={scored['matched']}/{scored['checked']} "
                f"({scored['precision_at_5']:.0%}) unique_texts={out['unique_texts_searched']}"
            )
            rows.append({
                "suite": "review_retrieval",
                "id": case["id"],
                "passed": passed,
                "expected": f"theme precision@5 >= {case['min_precision_at_5']:.0%}",
                "actual": f"{scored['matched']}/{scored['checked']} ({scored['precision_at_5']:.0%})",
                "metric": f"unique_texts={out['unique_texts_searched']}",
            })
            md_lines.extend([
                "## Review Retrieval",
                f"- {case['id']} precision@5: **{scored['matched']}/{scored['checked']} "
                f"({scored['precision_at_5']:.0%})** (indexed texts matched: {out['unique_texts_searched']})",
                "",
            ])

    # 3. Router accuracy
    if args.only in (None, "router"):
        cases = data["router_cases"]
        print(f"Running router benchmark ({len(cases)} questions)...")
        correct = 0
        for i, case in enumerate(cases, 1):
            decision = router_agent.route_question(case["question"])
            ok = decision["route"] == case["expected_route"]
            correct += int(ok)
            print(f"  [{i}/{len(cases)}] {case['id']} expected={case['expected_route']} actual={decision['route']} {'OK' if ok else 'MISS'}")
            rows.append({
                "suite": "router",
                "id": case["id"],
                "passed": ok,
                "expected": case["expected_route"],
                "actual": decision["route"],
                "metric": json.dumps(decision["filters"]),
            })
            if args.delay > 0 and i < len(cases):
                time.sleep(args.delay)

        n = len(cases)
        md_lines.extend([
            "## Router Accuracy",
            f"- Accuracy: **{correct}/{n} ({100 * correct / n:.0f}%)**",
            "",
        ])

    csv_path = RESULTS_DIR / f"rag_benchmark{suffix}_{stamp}.csv"
    md_path = RESULTS_DIR / f"rag_benchmark{suffix}_{stamp}.md"
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["suite", "id", "passed", "expected", "actual", "metric"])
        writer.writeheader()
        writer.writerows(rows)

    md_lines.extend([
        "## Per-case Results",
        "| Suite | ID | Pass | Expected | Actual | Metric |",
        "|---|---|---|---|---|---|",
    ])
    for r in rows:
        md_lines.append(f"| {r['suite']} | {r['id']} | {'PASS' if r['passed'] else 'FAIL'} | {r['expected']} | {r['actual']} | {r['metric']} |")
    md_path.write_text("\n".join(md_lines) + "\n", encoding="utf-8")

    print(f"\nSaved reports:\n  {csv_path}\n  {md_path}")


if __name__ == "__main__":
    main()
