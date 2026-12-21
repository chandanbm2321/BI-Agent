"""Generate varied, realistic customer reviews with the Gemini free tier.

Why: the reviews in the base dataset were built from only 27 repeated sentences, which is far too
little variety to test search by meaning. This script creates distinct reviews for each
product and theme (delivery complaint, quality complaint, mixed, positive), so a review that names a product is
always attached to that product.

Usage (from the project root, virtual environment active):
    python src\\generate_reviews.py                       about 250 requests, roughly 30 minutes
    python src\\generate_reviews.py --only-category Books try one category first (about 40 requests)
    python src\\generate_reviews.py --per-bucket 8        fewer reviews per product and theme

It is safe to stop and start again: reviews already saved are kept, and only missing ones are requested.
The output (rag/reviews_generated.json) is meant to be committed to Git, so other people can reproduce
the project without running this step.
"""
import argparse
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path

import llm
from generate_data import CATALOG

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT = ROOT / "rag" / "reviews_generated.json"
MIN_POOL = 6   # fewest reviews per product and theme that the enrichment step accepts
FRAME_WORDS = 4   # a review's "opening frame" is its first few words, with the product name replaced
FRAME_LIMIT = 3   # at most this many reviews of one theme may share the same opening frame

THEMES = {
    "delivery_negative": ("The customer is unhappy about delivery: the parcel came late, the courier delayed or "
                          "rescheduled, tracking did not update, or the package arrived damaged after a long wait. "
                          "The product itself may be fine."),
    "quality_negative": ("The customer is unhappy with the product itself: poor quality, stopped working, wrong size "
                         "or fit, colour different from the photo, or not as described. "
                         "Do NOT mention delivery, couriers or delays."),
    "mixed": ("The customer has mixed feelings: some things are good and some are average. "
              "Do NOT complain about delivery or delays."),
    "positive": ("The customer is happy: good quality, value for money, as described, neat packaging. "
                 "Do NOT complain about delivery or delays."),
}

DELIVERY_WORDS = re.compile(r"deliver|courier|late|delay|parcel|package|shipping|shipment|arriv|tracking|der se|dispatch", re.I)
DELIVERY_COMPLAINT = re.compile(r"\b(late|later|delay|delayed|delays|delaying|courier|rescheduled|der se|der hui)\b", re.I)

SYSTEM = """You write realistic customer reviews for an Indian online store.
Reply with ONE JSON object and nothing else, in exactly this shape:
{"reviews": [{"text": "...", "language": "en"}, {"text": "...", "language": "hinglish"}]}
Rules:
- Reviews are 6 to 40 words, written the way real customers write. About a third should be short (6 to 15 words).
- Some reviews should be a little messy: a small typo, a missing full stop, or an incomplete sentence.
- About 80% in English and 20% in Hinglish (Hindi written in English letters). Set "language" to "en" or "hinglish".
- Every review is about the exact product named in the request. Vary the tone, length and wording a lot.
  Mention concrete details such as size, colour, features or how long it lasted.
- No two reviews may start with the same three words.
- No brand names, no personal names, no phone numbers, no emojis.
- Follow the theme exactly."""


def normalise(text: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", text.lower()).strip()


def first_words(text: str, n: int = 3) -> str:
    return " ".join(normalise(text).split()[:n])


def frame(text: str, product: str) -> str:
    """The first few words of a review with the product name replaced, to spot copy-paste openings."""
    cleaned = normalise(text)
    name = normalise(product)
    if name:
        cleaned = cleaned.replace(name, "PRODUCT")
    return " ".join(cleaned.split()[:FRAME_WORDS])


def count_frames(buckets: dict) -> dict:
    """How often each (theme, opening frame) is already used by the saved reviews."""
    counts: dict = {}
    for key, pool in buckets.items():
        parts = key.split("|")
        if len(parts) != 3:
            continue
        _, product, theme = parts
        for review in pool:
            marker = (theme, frame(review["text"], product))
            counts[marker] = counts.get(marker, 0) + 1
    return counts


def is_valid(text: str, theme: str) -> bool:
    words = text.split()
    if not 6 <= len(words) <= 60:
        return False
    if re.search(r"\d{8,}", text) or any(ord(c) > 0x2FFF for c in text):
        return False                      # phone-like numbers and emojis
    if theme == "delivery_negative":
        return bool(DELIVERY_WORDS.search(text))
    return not DELIVERY_COMPLAINT.search(text)


def parse_reviews(raw: str) -> list:
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", (raw or "").strip(), flags=re.IGNORECASE)
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start == -1 or end <= start:
        return []
    try:
        data = json.loads(cleaned[start:end + 1])
    except json.JSONDecodeError:
        return []
    items = data.get("reviews", []) if isinstance(data, dict) else []
    return [r for r in items if isinstance(r, dict) and isinstance(r.get("text"), str)]


def save(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description="Generate varied customer reviews.")
    parser.add_argument("--per-bucket", type=int, default=12, help="reviews wanted per product and theme")
    parser.add_argument("--batch", type=int, default=12, help="reviews requested per API call")
    parser.add_argument("--delay", type=float, default=6.0, help="seconds between API calls (free-tier limits)")
    parser.add_argument("--max-attempts", type=int, default=8, help="API calls allowed per bucket")
    parser.add_argument("--only-category", help="generate for one product category only")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()

    data = json.loads(args.out.read_text(encoding="utf-8")) if args.out.exists() else {"buckets": {}}
    old_keys = [k for k in data["buckets"] if len(k.split("|")) != 3]
    for key in old_keys:                      # leftovers from the earlier per-category version
        del data["buckets"][key]
    if old_keys:
        print(f"Removed {len(old_keys)} old category-level buckets that are no longer used.")
    frame_counts = count_frames(data["buckets"])
    data["meta"] = {"model": llm.model_name(), "updated": datetime.now().strftime("%Y-%m-%d %H:%M"),
                    "per_bucket": args.per_bucket}

    categories = [c for c in CATALOG if not args.only_category or c == args.only_category]
    if not categories:
        sys.exit(f"Unknown category. Choose from: {', '.join(CATALOG)}")
    buckets = [(c, product, t) for c in categories for product in CATALOG[c][3] for t in THEMES]
    print(f"Model {llm.model_name()}. {len(buckets)} buckets, {args.per_bucket} reviews each. "
          f"Already saved: {sum(len(v) for v in data['buckets'].values())} reviews.\n")

    for index, (category, product, theme) in enumerate(buckets, start=1):
        key = f"{category}|{product}|{theme}"
        pool = data["buckets"].setdefault(key, [])
        seen_text = {normalise(r["text"]) for r in pool}
        seen_start = {first_words(r["text"]) for r in pool}
        attempts = 0
        while len(pool) < args.per_bucket and attempts < args.max_attempts:
            attempts += 1
            wanted = min(args.batch, args.per_bucket - len(pool) + 3)   # a few extra, some get rejected
            user = (f"Product: {product}\nProduct category: {category}\nTheme key: {theme}\n"
                    f"Theme: {THEMES[theme]}\n\nWrite {wanted} distinct reviews of this exact product.")
            try:
                raw = llm.generate(SYSTEM, user, json_output=True)
            except llm.LLMError as exc:
                print(f"  warning: {exc}")
                time.sleep(args.delay * 2)
                continue

            accepted = rejected = 0
            for item in parse_reviews(raw):
                text = " ".join(item["text"].split())
                marker = (theme, frame(text, product))
                if (len(pool) >= args.per_bucket or not is_valid(text, theme)
                        or normalise(text) in seen_text or first_words(text) in seen_start
                        or frame_counts.get(marker, 0) >= FRAME_LIMIT):
                    rejected += 1
                    continue
                frame_counts[marker] = frame_counts.get(marker, 0) + 1
                language = item.get("language") if item.get("language") in ("en", "hinglish") else "en"
                pool.append({"text": text, "language": language})
                seen_text.add(normalise(text))
                seen_start.add(first_words(text))
                accepted += 1
            save(args.out, data)
            print(f"[{index:3d}/{len(buckets)}] {key:56s} {len(pool):3d}/{args.per_bucket} (+{accepted}, rejected {rejected})")
            if len(pool) < args.per_bucket:
                time.sleep(args.delay)

    keys = [f"{c}|{p}|{t}" for c, p, t in buckets]
    total = sum(len(data["buckets"].get(k, [])) for k in keys)
    short = [k for k in keys if len(data["buckets"].get(k, [])) < MIN_POOL]
    print(f"\nDone. {total} reviews saved in {args.out.relative_to(ROOT) if args.out.is_relative_to(ROOT) else args.out}.")
    if short:
        print(f"These buckets have fewer than {MIN_POOL} reviews. Run the script again to fill them:\n  " + "\n  ".join(short))
        sys.exit(1)


if __name__ == "__main__":
    main()
