"""Unit tests for the pgvector RAG retrieval layer (chunking, formatting, retriever, and LLM retries).

Run with:  python -m pytest tests -v
"""
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import llm  # noqa: E402
import rag_retriever  # noqa: E402
from rag_core import (  # noqa: E402
    chunk_policy_markdown,
    cosine_similarities,
    format_pgvector,
    rank_candidates,
    text_hash,
)


# --- Policy chunking ---------------------------------------------------------

def test_chunk_policy_markdown_splits_sections_and_keeps_intro():
    md = (
        "# Returns Policy\n\n"
        "Applies to all orders.\n\n"
        "## Return window\n"
        "Return within 15 days.\n\n"
        "## Fees\n"
        "Rs 60 for change of mind.\n"
    )
    chunks = chunk_policy_markdown("returns_policy.md", md)
    assert len(chunks) == 2
    assert chunks[0]["chunk_id"] == "returns_policy::return-window"
    assert chunks[0]["doc_title"] == "Returns Policy"
    assert "Applies to all orders." in chunks[0]["chunk_text"]
    assert "Return within 15 days." in chunks[0]["chunk_text"]
    assert chunks[1]["chunk_id"] == "returns_policy::fees"
    assert "Rs 60" in chunks[1]["chunk_text"]


def test_chunk_policy_markdown_handles_duplicate_headings():
    md = "# Guide\n\n## Rules\nFirst.\n\n## Rules\nSecond.\n"
    chunks = chunk_policy_markdown("guide.md", md)
    assert [c["chunk_id"] for c in chunks] == ["guide::rules", "guide::rules-2"]


def test_chunk_policy_markdown_all_real_policy_files():
    policy_dir = ROOT / "rag" / "policies"
    files = sorted(policy_dir.glob("*.md"))
    assert len(files) == 8

    all_ids = []
    for path in files:
        chunks = chunk_policy_markdown(path.name, path.read_text(encoding="utf-8"))
        assert len(chunks) >= 2, f"{path.name} produced too few chunks"
        for c in chunks:
            assert c["chunk_text"].strip()
            all_ids.append(c["chunk_id"])

    assert len(all_ids) == len(set(all_ids)), "Duplicate chunk_ids across policy docs"


# --- Hashing, pgvector formatting & cosine similarity ------------------------

def test_text_hash_trims_ascii_whitespace():
    assert text_hash("  hello world \n\t") == text_hash("hello world")
    assert len(text_hash("hello")) == 32


def test_format_pgvector_valid_and_invalid():
    assert format_pgvector([0.5, -1.25]) == "[0.50000000,-1.25000000]"
    with pytest.raises(ValueError):
        format_pgvector([])
    with pytest.raises(ValueError):
        format_pgvector([0.1, float("nan")])


def test_cosine_similarities_ordering_and_zero_vectors():
    q = np.array([1.0, 0.0], dtype=np.float32)
    m = np.array([[1.0, 0.0], [0.0, 1.0], [0.0, 0.0], [-1.0, 0.0]], dtype=np.float32)
    sims = cosine_similarities(q, m)
    assert np.isclose(sims[0], 1.0)
    assert np.isclose(sims[1], 0.0)
    assert np.isclose(sims[2], 0.0)
    assert np.isclose(sims[3], -1.0)

    zero_q = cosine_similarities(np.array([0.0, 0.0]), m)
    assert np.all(zero_q == 0.0)


def test_rank_candidates_filters_and_deduplicates():
    items = [
        {"id": "a1", "key": "dup", "review_count": 3},
        {"id": "b1", "key": "other", "review_count": 1},
        {"id": "a2", "key": "dup", "review_count": 2},
        {"id": "c1", "key": "low", "review_count": 5},
    ]
    embeddings = [
        [1.0, 0.0],
        [0.8, 0.6],
        [0.9, 0.435],
        [0.0, 1.0],
    ]
    ranked = rank_candidates(
        [1.0, 0.0],
        items,
        embeddings,
        top_k=5,
        min_score=0.5,
        dedupe_key=lambda x: x["key"],
    )
    assert [r["key"] for r in ranked] == ["dup", "other"]
    assert ranked[0]["id"] == "a1"
    assert ranked[0]["match_count"] == 5


# --- pgvector Retriever with mocked DB + embeddings --------------------------

def test_search_policies_uses_pgvector_cosine_operator(monkeypatch):
    captured = {}

    def fake_run_query(sql, params=None):
        captured["sql"] = sql
        captured["params"] = params
        return pd.DataFrame([
            {
                "chunk_id": "returns::window",
                "doc_name": "returns_policy.md",
                "doc_title": "Returns Policy",
                "section_heading": "Return window",
                "chunk_text": "Return within 15 days.",
                "score": 0.9123,
            }
        ])

    monkeypatch.setattr(rag_retriever.db, "run_query", fake_run_query)
    monkeypatch.setattr(rag_retriever.llm, "embed_query", lambda q: [0.99, 0.1])

    hits = rag_retriever.search_policies("how many days to return?", top_k=2, min_score=0.2)
    assert len(hits) == 1
    assert hits[0]["chunk_id"] == "returns::window"
    assert hits[0]["score"] == 0.9123
    assert "<=> CAST(:query_vec AS vector)" in captured["sql"]
    assert captured["params"]["query_vec"] == "[0.99000000,0.10000000]"
    assert captured["params"]["top_k"] == 2


def test_search_reviews_passes_sql_filters_and_pgvector(monkeypatch):
    captured = {}

    def fake_run_query(sql, params=None):
        captured["sql"] = sql
        captured["params"] = params
        return pd.DataFrame([
            {
                "text_hash": "h1",
                "review_text": "Parcel came 5 days late",
                "review_count": 4,
                "avg_rating": 1.5,
                "earliest_order_date": "2025-10-02",
                "latest_order_date": "2025-10-29",
                "products": ["Wireless Earbuds"],
                "categories": ["Electronics"],
                "regions": ["South"],
                "score": 0.8842,
                "total_matching_reviews": 120,
                "unique_texts_searched": 45,
            }
        ])

    monkeypatch.setattr(rag_retriever.db, "run_query", fake_run_query)
    monkeypatch.setattr(rag_retriever.llm, "embed_query", lambda q: [1.0, 0.0])

    out = rag_retriever.search_reviews(
        "late delivery",
        region="South",
        date_from="2025-10-01",
        date_to="2025-10-31",
        max_rating=2,
        top_k=5,
    )
    assert out["total_matching_reviews"] == 120
    assert out["unique_texts_searched"] == 45
    assert len(out["results"]) == 1
    assert out["results"][0]["score"] == 0.8842
    assert captured["params"]["region"] == "South"
    assert captured["params"]["date_from"] == "2025-10-01"
    assert captured["params"]["max_rating"] == 2
    assert "LOWER(c.region) = LOWER(:region)" in captured["sql"]
    assert "<=> CAST(:query_vec AS vector)" in captured["sql"]


# --- Refactored LLM retry logic ----------------------------------------------

def test_embed_texts_retries_on_transient_503(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(llm.time, "sleep", lambda _: None)

    attempts = {"n": 0}

    class FakeModels:
        def embed_content(self, model, contents, config):
            attempts["n"] += 1
            if attempts["n"] == 1:
                err = RuntimeError("503 UNAVAILABLE")
                err.code = 503
                raise err
            return SimpleNamespace(embeddings=[SimpleNamespace(values=[0.1, 0.2]) for _ in contents])

    monkeypatch.setattr(llm, "_get_client", lambda: SimpleNamespace(models=FakeModels()))
    vecs = llm.embed_texts(["a", "b"])
    assert attempts["n"] == 2
    assert vecs == [[0.1, 0.2], [0.1, 0.2]]


def test_call_with_retry_raises_clear_error_on_404(monkeypatch):
    def fail():
        err = RuntimeError("NOT_FOUND")
        err.code = 404
        raise err

    with pytest.raises(llm.LLMError, match="GEMINI_EMBEDDING_MODEL"):
        llm._call_with_retry(fail, model="bad-model", env_var="GEMINI_EMBEDDING_MODEL")
