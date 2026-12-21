"""Build or update the PostgreSQL + pgvector RAG index for policies and customer reviews.

Stores embeddings in pgvector `vector(768)` columns with HNSW cosine indexes.
Safe to stop and re-run: items already embedded with the current model are skipped unless
--rebuild is passed.

Usage (from the project root, virtual environment active):
    python src\\build_rag_index.py --dry-run
    python src\\build_rag_index.py --only policies
    python src\\build_rag_index.py --only reviews --delay 1.0
    python src\\build_rag_index.py
"""
import argparse
import sys
import time
from pathlib import Path

from sqlalchemy import text

ROOT = Path(__file__).resolve().parent.parent
POLICIES_DIR = ROOT / "rag" / "policies"
SCHEMA_FILE = ROOT / "sql" / "03_rag_schema.sql"

sys.path.insert(0, str(Path(__file__).resolve().parent))
import db  # noqa: E402
import llm  # noqa: E402
from rag_core import chunk_policy_markdown, format_pgvector, text_hash  # noqa: E402


def ensure_rag_tables(*, rebuild: bool = False, only: str | None = None) -> None:
    sql_text = SCHEMA_FILE.read_text(encoding="utf-8")
    try:
        with db.get_engine().begin() as conn:
            if rebuild:
                if only == "policies":
                    conn.execute(text("DROP TABLE IF EXISTS rag_policy_chunks CASCADE"))
                elif only == "reviews":
                    conn.execute(text("DROP TABLE IF EXISTS rag_review_embeddings CASCADE"))
                else:
                    conn.execute(text("DROP TABLE IF EXISTS rag_policy_chunks, rag_review_embeddings CASCADE"))
            for stmt in sql_text.split(";"):
                cleaned = stmt.strip()
                if cleaned:
                    conn.execute(text(cleaned))
    except Exception as exc:
        msg = str(exc)
        if "extension" in msg.lower() and "vector" in msg.lower():
            sys.exit(
                "pgvector is not installed in PostgreSQL yet.\n"
                "Install the Windows binary matching your PostgreSQL version from:\n"
                "  https://github.com/andreiramani/pgvector_pgsql_windows/releases\n"
                "Copy vector.dll into PostgreSQL\\<version>\\lib and vector.control + vector--*.sql\n"
                "into PostgreSQL\\<version>\\share\\extension, then re-run this script."
            )
        raise


def load_policy_chunks() -> list[dict[str, str]]:
    if not POLICIES_DIR.exists():
        sys.exit(f"Policy folder not found: {POLICIES_DIR}")
    chunks: list[dict[str, str]] = []
    for path in sorted(POLICIES_DIR.glob("*.md")):
        chunks.extend(chunk_policy_markdown(path.name, path.read_text(encoding="utf-8")))
    return chunks


def index_policies(*, model: str, rebuild: bool, dry_run: bool, delay: float) -> None:
    chunks = load_policy_chunks()
    print(f"Policy files scanned: {len(list(POLICIES_DIR.glob('*.md')))} -> {len(chunks)} section chunks.")

    existing: set[str] = set()
    if not rebuild:
        try:
            with db.get_engine().connect() as conn:
                rows = conn.execute(
                    text("SELECT chunk_id FROM rag_policy_chunks WHERE embedding_model = :model"),
                    {"model": model},
                ).fetchall()
                existing = {r[0] for r in rows}
        except Exception:
            if not dry_run:
                raise

    pending = [c for c in chunks if c["chunk_id"] not in existing]
    print(f"Policy chunks to embed: {len(pending)} (already indexed with {model}: {len(existing)})")
    if dry_run or not pending:
        return

    vectors = llm.embed_texts(
        [c["chunk_text"] for c in pending],
        task_type="RETRIEVAL_DOCUMENT",
        delay_seconds=delay,
    )
    upsert = text(
        """
        INSERT INTO rag_policy_chunks
            (chunk_id, doc_name, doc_title, section_heading, chunk_text, embedding, embedding_model, updated_at)
        VALUES
            (:chunk_id, :doc_name, :doc_title, :section_heading, :chunk_text,
             CAST(:embedding AS vector), :embedding_model, NOW())
        ON CONFLICT (chunk_id) DO UPDATE SET
            doc_name = EXCLUDED.doc_name,
            doc_title = EXCLUDED.doc_title,
            section_heading = EXCLUDED.section_heading,
            chunk_text = EXCLUDED.chunk_text,
            embedding = EXCLUDED.embedding,
            embedding_model = EXCLUDED.embedding_model,
            updated_at = NOW()
        """
    )
    with db.get_engine().begin() as conn:
        for chunk, vec in zip(pending, vectors):
            conn.execute(upsert, {**chunk, "embedding": format_pgvector(vec), "embedding_model": model})
    print(f"Saved {len(pending)} policy chunk embeddings to rag_policy_chunks.")


def index_reviews(*, model: str, rebuild: bool, dry_run: bool, delay: float, batch_size: int) -> None:
    with db.get_engine().connect() as conn:
        rows = conn.execute(
            text(
                """
                SELECT DISTINCT btrim(review_text, E' \t\r\n') AS cleaned_text
                FROM reviews
                WHERE review_text IS NOT NULL
                  AND btrim(review_text, E' \t\r\n') <> ''
                ORDER BY 1
                """
            )
        ).fetchall()
    distinct_texts = [r[0] for r in rows]
    print(f"Distinct non-empty review texts in PostgreSQL: {len(distinct_texts)}")
    if len(distinct_texts) <= 35:
        print("WARNING: Only <= 35 distinct review texts found. Run 'python src\\enrich_reviews.py' first "
              "if you want to embed the 2,880 enriched reviews.")

    existing: set[str] = set()
    if not rebuild:
        try:
            with db.get_engine().connect() as conn:
                rows = conn.execute(
                    text("SELECT text_hash FROM rag_review_embeddings WHERE embedding_model = :model"),
                    {"model": model},
                ).fetchall()
                existing = {r[0] for r in rows}
        except Exception:
            if not dry_run:
                raise

    pending = [(text_hash(t), t) for t in distinct_texts if text_hash(t) not in existing]
    batches = (len(pending) + batch_size - 1) // batch_size if pending else 0
    print(f"Review texts to embed: {len(pending)} across {batches} batch(es) "
          f"(already indexed with {model}: {len(existing)})")
    if dry_run or not pending:
        return

    upsert = text(
        """
        INSERT INTO rag_review_embeddings
            (text_hash, review_text, embedding, embedding_model, updated_at)
        VALUES
            (:text_hash, :review_text, CAST(:embedding AS vector), :embedding_model, NOW())
        ON CONFLICT (text_hash) DO UPDATE SET
            review_text = EXCLUDED.review_text,
            embedding = EXCLUDED.embedding,
            embedding_model = EXCLUDED.embedding_model,
            updated_at = NOW()
        """
    )

    saved = 0
    for start in range(0, len(pending), batch_size):
        chunk = pending[start:start + batch_size]
        vectors = llm.embed_texts(
            [item[1] for item in chunk],
            task_type="RETRIEVAL_DOCUMENT",
            batch_size=batch_size,
        )
        with db.get_engine().begin() as conn:
            for (h, txt), vec in zip(chunk, vectors):
                conn.execute(upsert, {
                    "text_hash": h,
                    "review_text": txt,
                    "embedding": format_pgvector(vec),
                    "embedding_model": model,
                })
        saved += len(chunk)
        print(f"  [{saved}/{len(pending)}] review embeddings saved")
        if delay > 0 and start + batch_size < len(pending):
            time.sleep(delay)

    print(f"Done. Saved {saved} review embeddings to rag_review_embeddings.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Build PostgreSQL + pgvector RAG embedding index.")
    parser.add_argument("--only", choices=("policies", "reviews"), help="Index only one corpus.")
    parser.add_argument("--rebuild", action="store_true", help="Drop/recreate RAG tables and re-embed all items.")
    parser.add_argument("--dry-run", action="store_true", help="Show counts without calling the API or writing.")
    parser.add_argument("--delay", type=float, default=62.0, help="Seconds to pause between embedding batches (free tier is 100 texts/min).")
    parser.add_argument("--batch-size", type=int, default=llm.EMBED_BATCH_SIZE, help="Texts per embed request.")
    args = parser.parse_args()

    model = llm.embedding_model_name()
    print(f"Using embedding model: {model} (dim={llm.EMBEDDING_DIMENSIONS})")

    if not args.dry_run:
        ensure_rag_tables(rebuild=args.rebuild, only=args.only)

    if args.only in (None, "policies"):
        index_policies(model=model, rebuild=args.rebuild, dry_run=args.dry_run, delay=args.delay)
    if args.only in (None, "reviews"):
        index_reviews(
            model=model,
            rebuild=args.rebuild,
            dry_run=args.dry_run,
            delay=args.delay,
            batch_size=args.batch_size,
        )


if __name__ == "__main__":
    main()
