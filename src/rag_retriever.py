"""Semantic retriever using PostgreSQL + pgvector (`<=>` cosine distance) and HNSW indexes.

All vector similarity scoring and SQL metadata filtering execute inside read-only PostgreSQL
transactions. Duplicate review texts are collapsed with exact counts.

CLI examples (from the project root, virtual environment active):
    python src\\rag_retriever.py --policies "What is the return window for electronics?"
    python src\\rag_retriever.py --reviews "late delivery and courier delay" --region South --from 2025-10-01 --to 2025-10-31
"""
import argparse
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import db  # noqa: E402
import llm  # noqa: E402
from rag_core import format_pgvector  # noqa: E402


def _normalize_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return [str(x) for x in value if x is not None]
    return [str(value)]


def search_policies(
    query: str,
    *,
    top_k: int = 4,
    min_score: float = 0.25,
) -> list[dict[str, Any]]:
    """Search policy document chunks inside PostgreSQL via pgvector cosine distance (`<=>`)."""
    model = llm.embedding_model_name()
    query_literal = format_pgvector(llm.embed_query(query))
    df = db.run_query(
        """
        SELECT
            chunk_id,
            doc_name,
            doc_title,
            section_heading,
            chunk_text,
            ROUND((1 - (embedding <=> CAST(:query_vec AS vector)))::numeric, 4) AS score
        FROM rag_policy_chunks
        WHERE embedding_model = :model
          AND (1 - (embedding <=> CAST(:query_vec AS vector))) >= :min_score
        ORDER BY embedding <=> CAST(:query_vec AS vector)
        LIMIT :top_k
        """,
        params={
            "model": model,
            "query_vec": query_literal,
            "min_score": float(min_score),
            "top_k": int(top_k),
        },
    )
    if df.empty:
        return []

    return [
        {
            "chunk_id": str(row["chunk_id"]),
            "doc_name": str(row["doc_name"]),
            "doc_title": str(row["doc_title"]),
            "section_heading": str(row["section_heading"]),
            "chunk_text": str(row["chunk_text"]),
            "score": float(row["score"]),
        }
        for _, row in df.iterrows()
    ]


def search_reviews(
    query: str,
    *,
    region: str | None = None,
    category: str | None = None,
    product_name: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    min_rating: int | None = None,
    max_rating: int | None = None,
    top_k: int = 8,
    min_score: float = 0.25,
) -> dict[str, Any]:
    """Search customer reviews in PostgreSQL with SQL metadata filters + pgvector cosine ranking."""
    model = llm.embedding_model_name()
    query_literal = format_pgvector(llm.embed_query(query))
    conditions = ["e.embedding_model = :model"]
    params: dict[str, Any] = {
        "model": model,
        "query_vec": query_literal,
        "min_score": float(min_score),
        "top_k": int(top_k),
    }
    active_filters: dict[str, Any] = {}

    if region:
        conditions.append("LOWER(c.region) = LOWER(:region)")
        params["region"] = region.strip()
        active_filters["region"] = region.strip()
    if category:
        conditions.append("LOWER(p.category) = LOWER(:category)")
        params["category"] = category.strip()
        active_filters["category"] = category.strip()
    if product_name:
        conditions.append("LOWER(p.product_name) LIKE LOWER(:product_pattern)")
        params["product_pattern"] = f"%{product_name.strip()}%"
        active_filters["product_name"] = product_name.strip()
    if date_from:
        conditions.append("o.order_date >= :date_from")
        params["date_from"] = date_from
        active_filters["date_from"] = date_from
    if date_to:
        conditions.append("o.order_date <= :date_to")
        params["date_to"] = date_to
        active_filters["date_to"] = date_to
    if min_rating is not None:
        conditions.append("r.rating >= :min_rating")
        params["min_rating"] = int(min_rating)
        active_filters["min_rating"] = int(min_rating)
    if max_rating is not None:
        conditions.append("r.rating <= :max_rating")
        params["max_rating"] = int(max_rating)
        active_filters["max_rating"] = int(max_rating)

    where_sql = " AND ".join(conditions)
    sql = f"""
        WITH filtered AS (
            SELECT
                e.text_hash,
                e.review_text,
                e.embedding,
                COUNT(*) AS review_count,
                ROUND(AVG(r.rating)::numeric, 2) AS avg_rating,
                MIN(o.order_date) AS earliest_order_date,
                MAX(o.order_date) AS latest_order_date,
                ARRAY_AGG(DISTINCT p.product_name ORDER BY p.product_name) AS products,
                ARRAY_AGG(DISTINCT p.category ORDER BY p.category) AS categories,
                ARRAY_AGG(DISTINCT c.region ORDER BY c.region) AS regions
            FROM reviews r
            JOIN orders o ON o.order_id = r.order_id
            JOIN customers c ON c.customer_id = r.customer_id
            JOIN products p ON p.product_id = r.product_id
            JOIN rag_review_embeddings e
              ON e.text_hash = md5(btrim(r.review_text, E' \t\r\n'))
            WHERE {where_sql}
            GROUP BY e.text_hash, e.review_text, e.embedding
        ),
        totals AS (
            SELECT
                COALESCE(SUM(review_count), 0) AS total_matching_reviews,
                COUNT(*) AS unique_texts_searched
            FROM filtered
        )
        SELECT
            f.text_hash,
            f.review_text,
            f.review_count,
            f.avg_rating,
            f.earliest_order_date,
            f.latest_order_date,
            f.products,
            f.categories,
            f.regions,
            ROUND((1 - (f.embedding <=> CAST(:query_vec AS vector)))::numeric, 4) AS score,
            t.total_matching_reviews,
            t.unique_texts_searched
        FROM filtered f
        CROSS JOIN totals t
        WHERE (1 - (f.embedding <=> CAST(:query_vec AS vector))) >= :min_score
        ORDER BY f.embedding <=> CAST(:query_vec AS vector)
        LIMIT :top_k
    """
    df = db.run_query(sql, params=params)
    if df.empty:
        return {
            "query": query,
            "filters": active_filters,
            "total_matching_reviews": 0,
            "unique_texts_searched": 0,
            "results": [],
        }

    total_matching_reviews = int(df.iloc[0]["total_matching_reviews"])
    unique_texts_searched = int(df.iloc[0]["unique_texts_searched"])
    results = [
        {
            "text_hash": str(row["text_hash"]),
            "review_text": str(row["review_text"]),
            "review_count": int(row["review_count"]),
            "avg_rating": float(row["avg_rating"]),
            "earliest_order_date": str(row["earliest_order_date"]),
            "latest_order_date": str(row["latest_order_date"]),
            "products": _normalize_list(row["products"]),
            "categories": _normalize_list(row["categories"]),
            "regions": _normalize_list(row["regions"]),
            "score": float(row["score"]),
        }
        for _, row in df.iterrows()
    ]
    return {
        "query": query,
        "filters": active_filters,
        "total_matching_reviews": total_matching_reviews,
        "unique_texts_searched": unique_texts_searched,
        "results": results,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Test pgvector retrieval over policies or reviews.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--policies", help="Query to search policy chunks.")
    group.add_argument("--reviews", help="Query to search customer reviews.")
    parser.add_argument("--region", help="Filter reviews by region (e.g. South).")
    parser.add_argument("--category", help="Filter reviews by category (e.g. Electronics).")
    parser.add_argument("--product", help="Filter reviews by product name substring.")
    parser.add_argument("--from", dest="date_from", help="Filter reviews from order date (YYYY-MM-DD).")
    parser.add_argument("--to", dest="date_to", help="Filter reviews up to order date (YYYY-MM-DD).")
    parser.add_argument("--min-rating", type=int, help="Minimum star rating (1-5).")
    parser.add_argument("--max-rating", type=int, help="Maximum star rating (1-5).")
    parser.add_argument("--top-k", type=int, default=5, help="Number of results to print.")
    parser.add_argument("--min-score", type=float, default=0.25, help="Minimum cosine similarity.")
    args = parser.parse_args()

    if args.policies:
        hits = search_policies(args.policies, top_k=args.top_k, min_score=args.min_score)
        if not hits:
            print("No matching policy chunks found.")
            return
        for i, h in enumerate(hits, 1):
            print(f"\n[{i}] score={h['score']:.4f}  {h['doc_name']} :: {h['section_heading']}")
            print(h["chunk_text"])
    else:
        out = search_reviews(
            args.reviews,
            region=args.region,
            category=args.category,
            product_name=args.product,
            date_from=args.date_from,
            date_to=args.date_to,
            min_rating=args.min_rating,
            max_rating=args.max_rating,
            top_k=args.top_k,
            min_score=args.min_score,
        )
        print(f"Matched {out['total_matching_reviews']} reviews ({out['unique_texts_searched']} distinct texts) "
              f"for filters={out['filters']}")
        for i, h in enumerate(out["results"], 1):
            prods = ", ".join(h["products"][:3])
            print(f"\n[{i}] score={h['score']:.4f}  count={h['review_count']}  avg_rating={h['avg_rating']}  "
                  f"products=[{prods}]")
            print(f"    {h['review_text']}")


if __name__ == "__main__":
    main()
