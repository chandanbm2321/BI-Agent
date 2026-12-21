"""Check which Gemini embedding models are available and test the chosen one.

Run from the project root with the virtual environment active:
    python src\\check_embeddings.py              list embedding models and test the default/configured one
    python src\\check_embeddings.py --list-only  only list available embedding models
"""
import argparse
import os
import sys
from pathlib import Path

import numpy as np
from dotenv import load_dotenv
from google import genai

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

sys.path.insert(0, str(Path(__file__).resolve().parent))
import llm  # noqa: E402
from rag_core import cosine_similarities  # noqa: E402


def list_embedding_models(client: genai.Client) -> list[str]:
    found: list[str] = []
    for m in client.models.list():
        actions = m.supported_actions or []
        name = (m.name or "").replace("models/", "")
        if "embedContent" in actions or "embed" in name.lower():
            found.append(name)
    return found


def main() -> None:
    parser = argparse.ArgumentParser(description="List and test Gemini embedding models.")
    parser.add_argument("--list-only", action="store_true", help="Only list available embedding models.")
    args = parser.parse_args()

    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        sys.exit("GEMINI_API_KEY was not found. Add GEMINI_API_KEY=your_key to .env first.")

    client = genai.Client(api_key=api_key)
    print("Available embedding models:\n")
    try:
        models = list_embedding_models(client)
    except Exception as exc:
        sys.exit(f"Could not list models: {type(exc).__name__}: {str(exc)[:300]}")

    for name in models:
        print(f"  {name}")
    print(f"\n{len(models)} embedding model(s) listed.")

    if args.list_only:
        return

    chosen = llm.embedding_model_name()
    print(f"\nTesting embedding model: {chosen} (dim={llm.EMBEDDING_DIMENSIONS})")
    try:
        query_vec = np.array(llm.embed_query("parcel arrived very late"), dtype=np.float32)
        doc_vecs = np.array(
            llm.embed_texts(
                [
                    "The package was delayed by a week and the courier rescheduled twice.",
                    "Returns are accepted within 15 days of delivery.",
                ],
                task_type="RETRIEVAL_DOCUMENT",
            ),
            dtype=np.float32,
        )
        sims = cosine_similarities(query_vec, doc_vecs)
        print(f"Vector length: {len(query_vec)}")
        print(f"Similarity to delivery-delay review: {sims[0]:.4f}")
        print(f"Similarity to returns-policy text:   {sims[1]:.4f}")
        if sims[0] > sims[1]:
            print("Embedding model works and ranks the matching text higher.")
        else:
            print("Embedding model responded, though the similarity ordering was unexpected.")
    except llm.LLMError as exc:
        sys.exit(f"Embedding test failed: {exc}")


if __name__ == "__main__":
    main()
