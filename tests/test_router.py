"""Unit tests for router_agent.py and run_rag_benchmark.py scoring helpers.

Run with:  python -m pytest tests -v
"""
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import router_agent  # noqa: E402
import run_rag_benchmark  # noqa: E402


def test_sanitize_filters_validates_values():
    raw = {
        "region": "south",
        "category": "electronics",
        "product_name": "Wireless Earbuds",
        "date_from": "2025-10-01",
        "date_to": "bad-date",
        "min_rating": 1,
        "max_rating": 99,
    }
    cleaned = router_agent.sanitize_filters(raw)
    assert cleaned == {
        "region": "South",
        "category": "Electronics",
        "product_name": "Wireless Earbuds",
        "date_from": "2025-10-01",
        "min_rating": 1,
    }


def test_route_question_parses_json_and_falls_back_on_invalid(monkeypatch):
    monkeypatch.setattr(
        router_agent.llm,
        "generate",
        lambda sys_p, user_p, json_output=False: json.dumps({
            "route": "policy_rag",
            "policy_query": "return window",
            "review_query": "",
            "filters": {},
            "message": "",
        }),
    )
    decision = router_agent.route_question("What is the return window?")
    assert decision["route"] == "policy_rag"
    assert decision["policy_query"] == "return window"

    monkeypatch.setattr(router_agent.llm, "generate", lambda *a, **kw: "not json at all")
    fallback = router_agent.route_question("Total revenue?")
    assert fallback["route"] == "sql"


def test_answer_question_routes_policy_rag(monkeypatch):
    monkeypatch.setattr(
        router_agent,
        "route_question",
        lambda q: {
            "route": "policy_rag",
            "policy_query": "return window",
            "review_query": "",
            "filters": {},
            "message": "",
        },
    )
    monkeypatch.setattr(
        router_agent.rag_retriever,
        "search_policies",
        lambda q, top_k=4: [{
            "chunk_id": "returns_policy::return-window",
            "doc_name": "returns_policy.md",
            "doc_title": "Returns Policy",
            "section_heading": "Return window",
            "chunk_text": "Return within 15 days.",
            "score": 0.88,
        }],
    )
    monkeypatch.setattr(router_agent, "_synthesize_answer", lambda *a, **kw: "You have 15 days [returns_policy.md :: Return window].")

    out = router_agent.answer_question("How many days to return?", explain=True)
    assert out["status"] == "ok"
    assert out["route"] == "policy_rag"
    assert len(out["policy_hits"]) == 1
    assert "15 days" in out["explanation"]


def test_answer_question_routes_review_rag(monkeypatch):
    monkeypatch.setattr(
        router_agent,
        "route_question",
        lambda q: {
            "route": "review_rag",
            "policy_query": "",
            "review_query": "late delivery",
            "filters": {"region": "South"},
            "message": "",
        },
    )
    captured = {}

    def fake_search_reviews(q, top_k=6, **filters):
        captured["filters"] = filters
        return {
            "query": q,
            "filters": filters,
            "total_matching_reviews": 10,
            "unique_texts_searched": 5,
            "results": [{
                "text_hash": "abc",
                "review_text": "Parcel came very late.",
                "review_count": 3,
                "avg_rating": 1.5,
                "products": ["Air Fryer"],
                "score": 0.82,
            }],
        }

    monkeypatch.setattr(router_agent.rag_retriever, "search_reviews", fake_search_reviews)
    monkeypatch.setattr(router_agent, "_synthesize_answer", lambda *a, **kw: "Customers report late parcels.")

    out = router_agent.answer_question("What do South customers say about delivery?", explain=True)
    assert out["status"] == "ok"
    assert out["route"] == "review_rag"
    assert captured["filters"] == {"region": "South"}


def test_answer_question_routes_hybrid(monkeypatch):
    monkeypatch.setattr(
        router_agent,
        "route_question",
        lambda q: {
            "route": "hybrid",
            "policy_query": "late deliveries",
            "review_query": "late delivery",
            "filters": {"region": "South"},
            "message": "",
        },
    )
    monkeypatch.setattr(
        router_agent.text_to_sql,
        "answer_question",
        lambda q, explain=False: {
            "status": "ok",
            "sql": "SELECT 1",
            "df": pd.DataFrame([{"late_pct": 36.0}]),
            "assumptions": "Oct 2025",
            "attempts": 1,
            "message": "",
        },
    )
    monkeypatch.setattr(
        router_agent.rag_retriever,
        "search_policies",
        lambda q, top_k=3: [{"doc_name": "shipping_and_delivery.md", "section_heading": "Late deliveries", "chunk_text": "Rs 100 coupon", "score": 0.8}],
    )
    monkeypatch.setattr(
        router_agent.rag_retriever,
        "search_reviews",
        lambda q, top_k=6, **kw: {"filters": kw, "total_matching_reviews": 540, "unique_texts_searched": 100, "results": [{"review_text": "Very late delivery", "review_count": 5, "avg_rating": 2.0, "products": ["Air Fryer"], "score": 0.85}]},
    )
    monkeypatch.setattr(router_agent, "_synthesize_answer", lambda *a, **kw: "SQL shows 36% late; reviews mention delays.")

    out = router_agent.answer_question("Did late deliveries rise in South and what do reviews say?")
    assert out["status"] == "ok"
    assert out["route"] == "hybrid"
    assert out["sql"] == "SELECT 1"
    assert len(out["policy_hits"]) == 1
    assert len(out["review_out"]["results"]) == 1


def test_answer_question_refuses_unsafe(monkeypatch):
    monkeypatch.setattr(
        router_agent,
        "route_question",
        lambda q: {"route": "cannot_answer", "policy_query": "", "review_query": "", "filters": {}, "message": "Refused."},
    )
    out = router_agent.answer_question("DROP TABLE orders;")
    assert out["status"] == "cannot_answer"
    assert out["route"] == "cannot_answer"


def test_rag_benchmark_scoring_helpers():
    hits = [
        {"doc_name": "other.md", "section_heading": "Intro"},
        {"doc_name": "returns_policy.md", "section_heading": "Return window"},
    ]
    pol_score = run_rag_benchmark.score_policy_hits(hits, "returns_policy.md", ["Return window"])
    assert pol_score["hit_rank"] == 2
    assert pol_score["recall_at_3"] is True
    assert pol_score["mrr"] == 0.5

    rev_hits = [
        {"review_text": "Delivery was very late."},
        {"review_text": "Nice quality shirt."},
        {"review_text": "Courier delayed my parcel."},
    ]
    rev_score = run_rag_benchmark.score_review_hits(rev_hits, r"deliver|courier|late|delay")
    assert rev_score["matched"] == 2
    assert rev_score["checked"] == 3


def test_rag_questions_json_valid_and_docs_exist():
    data = json.loads((ROOT / "benchmark" / "rag_questions.json").read_text(encoding="utf-8"))
    assert len(data["policy_retrieval"]) >= 10
    assert len(data["router_cases"]) >= 8
    policy_dir = ROOT / "rag" / "policies"
    for case in data["policy_retrieval"]:
        assert (policy_dir / case["expected_doc"]).exists(), f"Missing doc: {case['expected_doc']}"
