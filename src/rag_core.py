"""Pure RAG logic: policy chunking, text hashing, pgvector formatting, and similarity helpers.

No database or network calls live here, so every function is fast and deterministic to test.
"""
import hashlib
import math
import re
from pathlib import Path
from typing import Any, Callable, Sequence

import numpy as np

WHITESPACE_CHARS = " \t\r\n"


def text_hash(text: str) -> str:
    """Deterministic 32-char MD5 hex hash matching PostgreSQL md5(btrim(text, E' \\t\\r\\n'))."""
    return hashlib.md5(text.strip(WHITESPACE_CHARS).encode("utf-8")).hexdigest()


def format_pgvector(vec: Sequence[float] | np.ndarray) -> str:
    """Format a 1D numeric vector as a PostgreSQL pgvector literal, e.g. '[0.1,-0.2]'."""
    values = [float(x) for x in vec]
    if not values:
        raise ValueError("Embedding vector must not be empty.")
    if any(not math.isfinite(x) for x in values):
        raise ValueError("Embedding vector contains NaN or infinite values.")
    return "[" + ",".join(f"{x:.8f}" for x in values) + "]"


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or "section"


def chunk_policy_markdown(doc_name: str, markdown_text: str) -> list[dict[str, str]]:
    """Split a policy Markdown document into section-level chunks.

    Each `## Heading` becomes one chunk that carries the document title and section heading
    for clear context during embedding and citation. If no `##` headings exist, the whole
    document is returned as one chunk.
    """
    stem = Path(doc_name).stem
    lines = markdown_text.splitlines()

    doc_title = stem.replace("_", " ").title()
    body_lines: list[str] = []
    title_found = False
    for line in lines:
        if not title_found and line.startswith("# "):
            doc_title = line[2:].strip()
            title_found = True
        else:
            body_lines.append(line)

    sections: list[tuple[str, list[str]]] = []
    current_heading: str | None = None
    current_lines: list[str] = []
    intro_lines: list[str] = []

    for line in body_lines:
        if line.startswith("## "):
            if current_heading is not None:
                sections.append((current_heading, current_lines))
            current_heading = line[3:].strip()
            current_lines = []
        elif current_heading is None:
            intro_lines.append(line)
        else:
            current_lines.append(line)

    if current_heading is not None:
        sections.append((current_heading, current_lines))

    intro_text = "\n".join(intro_lines).strip()
    chunks: list[dict[str, str]] = []
    seen_ids: dict[str, int] = {}

    def make_chunk(heading: str, content: str) -> dict[str, str]:
        base_id = f"{stem}::{_slugify(heading)}"
        count = seen_ids.get(base_id, 0) + 1
        seen_ids[base_id] = count
        chunk_id = base_id if count == 1 else f"{base_id}-{count}"
        full_text = f"{doc_title} — {heading}\n{content}".strip()
        return {
            "chunk_id": chunk_id,
            "doc_name": doc_name,
            "doc_title": doc_title,
            "section_heading": heading,
            "chunk_text": full_text,
        }

    if not sections:
        if intro_text:
            chunks.append(make_chunk("Overview", intro_text))
        return chunks

    for idx, (heading, sec_lines) in enumerate(sections):
        sec_text = "\n".join(sec_lines).strip()
        if not sec_text:
            continue
        if idx == 0 and intro_text:
            sec_text = f"{intro_text}\n\n{sec_text}"
        chunks.append(make_chunk(heading, sec_text))

    return chunks


def cosine_similarities(query_vec: np.ndarray, matrix: np.ndarray) -> np.ndarray:
    """Return cosine similarity between a 1D query vector and each row of a 2D matrix."""
    q = np.asarray(query_vec, dtype=np.float32)
    m = np.asarray(matrix, dtype=np.float32)
    if m.size == 0:
        return np.zeros(0, dtype=np.float32)
    if m.ndim == 1:
        m = m.reshape(1, -1)

    q_norm = float(np.linalg.norm(q))
    if q_norm == 0.0:
        return np.zeros(m.shape[0], dtype=np.float32)

    row_norms = np.linalg.norm(m, axis=1)
    dots = m @ q
    denom = row_norms * q_norm
    sims = np.zeros(m.shape[0], dtype=np.float32)
    valid = denom > 0.0
    sims[valid] = dots[valid] / denom[valid]
    return sims


def rank_candidates(
    query_vec: np.ndarray | list[float],
    items: list[dict[str, Any]],
    embeddings: np.ndarray | list[list[float]],
    *,
    top_k: int = 5,
    min_score: float = 0.0,
    dedupe_key: Callable[[dict[str, Any]], str] | None = None,
) -> list[dict[str, Any]]:
    """Rank candidate items by cosine similarity, with optional duplicate-aware collapsing."""
    if not items or top_k <= 0:
        return []
    if len(items) != len(embeddings):
        raise ValueError(f"items ({len(items)}) and embeddings ({len(embeddings)}) must have the same length.")

    sims = cosine_similarities(np.asarray(query_vec, dtype=np.float32), np.asarray(embeddings, dtype=np.float32))
    order = sorted(range(len(items)), key=lambda i: (-float(sims[i]), i))

    if dedupe_key is None:
        results: list[dict[str, Any]] = []
        for idx in order:
            score = float(sims[idx])
            if score < min_score:
                break
            row = dict(items[idx])
            row["score"] = round(score, 4)
            results.append(row)
            if len(results) >= top_k:
                break
        return results

    collapsed: dict[str, dict[str, Any]] = {}
    ordered_keys: list[str] = []
    for idx in order:
        score = float(sims[idx])
        if score < min_score:
            break
        item = items[idx]
        key = dedupe_key(item)
        inc = int(item.get("review_count", item.get("match_count", 1)))
        if key not in collapsed:
            row = dict(item)
            row["score"] = round(score, 4)
            row["match_count"] = inc
            collapsed[key] = row
            ordered_keys.append(key)
        else:
            collapsed[key]["match_count"] += inc

    return [collapsed[k] for k in ordered_keys[:top_k]]
