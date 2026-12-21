"""Replace the 27 repeated review sentences with the varied generated reviews.

This script WRITES to the database. It changes only the review_text column of the reviews table.

What it keeps the same:
  - Ratings, dates, orders and products are untouched, so the SQL benchmark results do not change.
  - Each review keeps its theme (delivery complaint, quality complaint, mixed, positive), so the planted
    pattern (delivery complaints in the South region in October 2025) is still there.
  - Duplicate reviews stay duplicates, and empty review texts stay empty.
  - The choice is deterministic, so running the script again gives exactly the same result.

Usage (from the project root, virtual environment active):
    python src\\enrich_reviews.py --dry-run     show what would change, write nothing
    python src\\enrich_reviews.py               update the database
"""
import argparse
import json
import random
import sys
from pathlib import Path

import pandas as pd
from sqlalchemy import text

import db
from generate_data import TEXT_DELIVERY_NEG, TEXT_MIXED, TEXT_POSITIVE, TEXT_QUALITY_NEG

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
DEFAULT_GENERATED = ROOT / "rag" / "reviews_generated.json"
MIN_POOL = 6

THEME_OF_TEMPLATE = {}
for sentences, theme in ((TEXT_DELIVERY_NEG, "delivery_negative"), (TEXT_QUALITY_NEG, "quality_negative"),
                         (TEXT_MIXED, "mixed"), (TEXT_POSITIVE, "positive")):
    for sentence in sentences:
        THEME_OF_TEMPLATE[sentence] = theme


def build_new_texts(reviews: pd.DataFrame, products: pd.DataFrame, buckets: dict) -> pd.DataFrame:
    """Return the reviews with columns theme, category and new_text."""
    out = reviews.merge(products[["product_id", "product_name", "category"]], on="product_id", how="left")
    out["theme"] = out["review_text"].map(THEME_OF_TEMPLATE)
    unmapped = out["review_text"].notna() & out["theme"].isna()
    if unmapped.any():
        sys.exit(f"{int(unmapped.sum())} reviews in data/reviews.csv do not contain the original templated text. "
                 "Recreate the file with:  python src\\generate_data.py")

    def pick(row):
        if pd.isna(row["theme"]):
            return None
        pool = buckets[f"{row['category']}|{row['product_name']}|{row['theme']}"]
        return pool[random.Random(f"{row['order_id']}|{row['product_id']}").randrange(len(pool))]["text"]

    out["new_text"] = out.apply(pick, axis=1)
    return out


def planted_pattern_check(enriched: pd.DataFrame) -> str:
    orders = pd.read_csv(DATA_DIR / "orders.csv", parse_dates=["order_date"])
    customers = pd.read_csv(DATA_DIR / "customers.csv")
    df = enriched.merge(orders[["order_id", "customer_id", "order_date"]], on="order_id", how="left",
                        suffixes=("", "_o")).merge(customers[["customer_id", "region"]], on="customer_id", how="left")
    df = df[df["theme"].notna()]
    target = (df["region"] == "South") & (df["order_date"] >= "2025-10-01") & (df["order_date"] < "2025-11-01")
    share = lambda part: 100 * (part["theme"] == "delivery_negative").mean()
    return (f"Delivery-complaint share of reviews: South in October 2025 = {share(df[target]):.0f}% "
            f"({int(target.sum())} reviews), all other reviews = {share(df[~target]):.0f}%")


def main():
    parser = argparse.ArgumentParser(description="Replace templated review text with varied generated text.")
    parser.add_argument("--dry-run", action="store_true", help="show the result without writing to the database")
    parser.add_argument("--generated", type=Path, default=DEFAULT_GENERATED)
    args = parser.parse_args()

    if not args.generated.exists():
        sys.exit(f"{args.generated} not found. Run first:  python src\\generate_reviews.py")
    buckets = json.loads(args.generated.read_text(encoding="utf-8"))["buckets"]
    products = pd.read_csv(DATA_DIR / "products.csv")
    needed = [f"{c}|{p}|{t}" for c, p in zip(products["category"], products["product_name"])
              for t in ("delivery_negative", "quality_negative", "mixed", "positive")]
    weak = [k for k in needed if len(buckets.get(k, [])) < MIN_POOL]
    if weak:
        shown = ", ".join(weak[:5]) + (f" and {len(weak) - 5} more" if len(weak) > 5 else "")
        sys.exit(f"{len(weak)} product and theme combinations have fewer than {MIN_POOL} reviews: {shown}. "
                 "Run python src\\generate_reviews.py again to fill them.")

    reviews = pd.read_csv(DATA_DIR / "reviews.csv")
    enriched = build_new_texts(reviews, products, buckets)

    before = reviews["review_text"].nunique()
    after = enriched["new_text"].nunique()
    print(f"Reviews: {len(reviews):,} rows, {int(reviews['review_text'].isna().sum()):,} empty.")
    print(f"Distinct review texts: {before} before, {after} after.")
    print("Reviews per theme:", enriched["theme"].value_counts().to_dict())
    print(planted_pattern_check(enriched))
    print("\nExamples:")
    for row in enriched[enriched["new_text"].notna()].sample(4, random_state=1).itertuples():
        print(f"  [{row.theme}, {row.product_name}] {row.new_text}")

    if args.dry_run:
        print("\nDry run: nothing was written.")
        return

    rows = [{"t": t, "i": i} for i, t in zip(enriched["review_id"], enriched["new_text"]) if isinstance(t, str)]
    with db.get_engine().begin() as conn:
        for start in range(0, len(rows), 5000):
            conn.execute(text("UPDATE reviews SET review_text = :t WHERE review_id = :i"), rows[start:start + 5000])
        distinct = conn.execute(text("SELECT COUNT(DISTINCT review_text) FROM reviews")).scalar()
    print(f"\nUpdated {len(rows):,} reviews. The database now has {distinct} distinct review texts.")


if __name__ == "__main__":
    main()
