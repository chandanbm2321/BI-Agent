"""Generate a synthetic Indian e-commerce dataset for the BI agent project.

Writes 8 CSV files into the data/ folder. The random seed is fixed, so every
run produces identical data. All data is synthetic: no real people or companies.

Two business patterns are planted on purpose so the agent can be tested on them:
  A) West region, August 2025: order volume drops about 40% and cancellations rise.
  B) South region, October 2025: many late deliveries, lower ratings, and
     delivery complaints in review text.
"""
from pathlib import Path

import numpy as np
import pandas as pd

SEED = 42
N_CUSTOMERS = 5000
N_ORDERS = 50000
START = pd.Timestamp("2024-01-01")
END = pd.Timestamp("2025-12-31")
OUT_DIR = Path(__file__).resolve().parent.parent / "data"

rng = np.random.default_rng(SEED)

GEOGRAPHY = {
    "South": {"weight": 0.28, "cities": [
        ("Bengaluru", "Karnataka"), ("Mysuru", "Karnataka"), ("Chennai", "Tamil Nadu"),
        ("Coimbatore", "Tamil Nadu"), ("Hyderabad", "Telangana"), ("Kochi", "Kerala"),
        ("Visakhapatnam", "Andhra Pradesh")]},
    "West": {"weight": 0.27, "cities": [
        ("Mumbai", "Maharashtra"), ("Pune", "Maharashtra"), ("Ahmedabad", "Gujarat"),
        ("Surat", "Gujarat"), ("Panaji", "Goa")]},
    "North": {"weight": 0.25, "cities": [
        ("New Delhi", "Delhi"), ("Noida", "Uttar Pradesh"), ("Lucknow", "Uttar Pradesh"),
        ("Jaipur", "Rajasthan"), ("Ludhiana", "Punjab"), ("Chandigarh", "Chandigarh")]},
    "East": {"weight": 0.12, "cities": [
        ("Kolkata", "West Bengal"), ("Bhubaneswar", "Odisha"), ("Patna", "Bihar"),
        ("Guwahati", "Assam")]},
    "Central": {"weight": 0.08, "cities": [
        ("Bhopal", "Madhya Pradesh"), ("Indore", "Madhya Pradesh"),
        ("Raipur", "Chhattisgarh"), ("Jabalpur", "Madhya Pradesh")]},
}
METRO_CITIES = {"Bengaluru", "Chennai", "Hyderabad", "Mumbai", "New Delhi", "Kolkata", "Pune"}

CATALOG = {
    "Electronics": (0.22, 499, 7999, [
        "Wireless Earbuds", "Bluetooth Speaker", "Smartwatch", "Power Bank 10000mAh",
        "USB-C Fast Charger", "Wireless Mouse", "Mechanical Keyboard", "Webcam HD",
        "Phone Tripod", "LED Desk Lamp"]),
    "Fashion": (0.25, 399, 4999, [
        "Cotton Kurta", "Denim Jeans", "Running Shoes", "Silk Saree", "Casual T-Shirt",
        "Formal Shirt", "Leather Wallet", "Sports Jacket", "Ethnic Dupatta", "Sunglasses"]),
    "Home & Kitchen": (0.20, 299, 6999, [
        "Pressure Cooker 5L", "Non-stick Tawa", "Mixer Grinder", "Steel Water Bottle",
        "Cotton Bedsheet", "Dinner Set 24pc", "Electric Kettle", "Storage Containers Set",
        "Wall Clock", "Air Fryer"]),
    "Beauty": (0.13, 149, 1999, [
        "Face Wash", "Sunscreen SPF50", "Hair Oil", "Moisturiser", "Lipstick",
        "Perfume 100ml", "Shampoo", "Beard Trimmer", "Face Serum", "Kajal"]),
    "Books": (0.08, 99, 899, [
        "Python Programming Guide", "Fiction Bestseller", "Self-help Paperback",
        "Competitive Exam Guide", "Children's Story Book", "Cookbook Indian Cuisine",
        "Biography Hardcover", "Notebook Pack of 5", "Reference Dictionary", "Comic Collection"]),
    "Sports & Fitness": (0.12, 199, 3999, [
        "Yoga Mat", "Dumbbell Set 10kg", "Cricket Bat", "Badminton Racket", "Football",
        "Resistance Bands", "Skipping Rope", "Gym Gloves", "Protein Shaker", "Fitness Tracker"]),
}

COD_SHARE = {"South": 0.18, "West": 0.20, "North": 0.30, "East": 0.38, "Central": 0.40}
PAYMENT_METHODS = ["UPI", "Cash on Delivery", "Credit Card", "Debit Card", "Net Banking", "Wallet"]
OTHER_SHARES = {"UPI": 0.50, "Credit Card": 0.20, "Debit Card": 0.15, "Net Banking": 0.10, "Wallet": 0.05}

COURIERS = ["Delhivery", "Blue Dart", "Ekart", "XpressBees", "India Post"]
COURIER_P = [0.34, 0.14, 0.26, 0.18, 0.08]

RETURN_REASONS_FASHION = (["Size or fit issue", "Not as described", "Defective product",
                           "Changed mind", "Damaged in transit"], [0.45, 0.15, 0.10, 0.20, 0.10])
RETURN_REASONS_OTHER = (["Defective product", "Not as described", "Wrong item received",
                         "Changed mind", "Damaged in transit"], [0.30, 0.25, 0.15, 0.15, 0.15])

TEXT_DELIVERY_NEG = [
    "Delivery was very late, took much longer than promised.",
    "Courier delayed the package by several days. Very disappointed.",
    "Delivery bahut late hui, 8 din lag gaye.",
    "Package arrived late and the tracking was not updating.",
    "Product is fine but the delivery delay ruined the experience.",
    "Ordered for a gift, but it arrived after the occasion because of the delay.",
    "Delivery partner kept rescheduling, got it very late.",
    "Box was damaged when it arrived after a long delay.",
]
TEXT_QUALITY_NEG = [
    "Quality is poor for the price.",
    "Stopped working after a week.",
    "Not as described in the listing.",
    "Size is too small, does not fit as shown.",
    "Colour looks different from the photo.",
    "Cheap material, would not recommend.",
    "Product quality bilkul acchi nahi hai.",
]
TEXT_MIXED = [
    "Okay product, nothing special.",
    "Works fine but packaging could be better.",
    "Average quality for this price.",
    "Decent, but delivery took a bit longer than expected.",
    "Product is fine. Not great, not bad.",
]
TEXT_POSITIVE = [
    "Great quality, totally worth the price.",
    "Fast delivery and well packed. Happy with the purchase.",
    "Very good product, paisa vasool.",
    "Exactly as described. Would buy again.",
    "Excellent value for money.",
    "Packaging was neat and delivery was on time.",
    "Loved it, my family liked it too.",
]


def make_customers():
    regions = list(GEOGRAPHY)
    weights = np.array([GEOGRAPHY[r]["weight"] for r in regions])
    chosen = rng.choice(regions, size=N_CUSTOMERS, p=weights / weights.sum())
    rows = []
    for i, region in enumerate(chosen, start=1):
        cities = GEOGRAPHY[region]["cities"]
        city, state = cities[rng.integers(len(cities))]
        rows.append((f"C{i:05d}", city, state, str(region)))
    df = pd.DataFrame(rows, columns=["customer_id", "city", "state", "region"])
    span = (pd.Timestamp("2025-09-30") - pd.Timestamp("2023-01-01")).days
    df["signup_date"] = pd.Timestamp("2023-01-01") + pd.to_timedelta(
        rng.integers(0, span, N_CUSTOMERS), unit="D")
    return df


def make_products():
    rows, weights = [], []
    pid = 1
    for category, (cat_weight, low, high, names) in CATALOG.items():
        for name in names:
            price = int(rng.uniform(low, high) // 10 * 10 + 9)
            rows.append((f"P{pid:03d}", name, category, float(price)))
            weights.append(cat_weight * rng.lognormal(0, 0.5))
            pid += 1
    df = pd.DataFrame(rows, columns=["product_id", "product_name", "category", "list_price"])
    w = np.array(weights)
    return df, w / w.sum()


def make_orders(customers):
    days = pd.date_range(START, END, freq="D")
    w = np.linspace(1.0, 1.4, len(days))

    def boost(start, end, factor):
        mask = (days >= start) & (days <= end)
        w[mask] *= factor

    boost("2024-10-25", "2024-11-08", 2.2)
    boost("2025-10-10", "2025-10-28", 2.2)
    boost("2024-01-20", "2024-01-26", 1.5)
    boost("2025-01-20", "2025-01-26", 1.5)
    w = w / w.sum()

    cust_w = rng.lognormal(0, 0.8, N_CUSTOMERS)
    cust_w = cust_w / cust_w.sum()

    orders = pd.DataFrame({
        "customer_idx": rng.choice(N_CUSTOMERS, size=N_ORDERS, p=cust_w),
        "order_date": pd.to_datetime(rng.choice(days.values, size=N_ORDERS, p=w)),
    })
    orders["region"] = customers["region"].values[orders["customer_idx"]]

    west_aug = (orders["region"] == "West") & orders["order_date"].between("2025-08-01", "2025-08-31")
    drop = west_aug & (rng.random(len(orders)) < 0.40)
    orders = orders[~drop].sort_values("order_date", kind="stable").reset_index(drop=True)

    orders["order_id"] = [f"O{i:06d}" for i in range(1, len(orders) + 1)]
    orders["customer_id"] = customers["customer_id"].values[orders["customer_idx"]]
    orders["city"] = customers["city"].values[orders["customer_idx"]]
    return orders


def make_items(orders, products, prod_p):
    n_items = rng.choice([1, 2, 3, 4], size=len(orders), p=[0.6, 0.25, 0.1, 0.05])
    rows = []
    for order_id, k in zip(orders["order_id"], n_items):
        for idx in rng.choice(len(products), size=k, replace=False, p=prod_p):
            qty = int(rng.choice([1, 2, 3], p=[0.8, 0.15, 0.05]))
            price = round(float(products["list_price"].iloc[idx]) * rng.uniform(0.80, 1.0), 2)
            rows.append((order_id, products["product_id"].iloc[idx], qty, price))
    items = pd.DataFrame(rows, columns=["order_id", "product_id", "quantity", "unit_price"])
    items.insert(0, "order_item_id", [f"OI{i:06d}" for i in range(1, len(items) + 1)])
    return items


def main():
    OUT_DIR.mkdir(exist_ok=True)

    customers = make_customers()
    products, prod_p = make_products()
    orders = make_orders(customers)
    items = make_items(orders, products, prod_p)

    totals = (items.assign(line=items["quantity"] * items["unit_price"])
              .groupby("order_id")["line"].sum().round(2))
    orders["order_total"] = orders["order_id"].map(totals)
    cat_by_product = products.set_index("product_id")["category"]
    items["category"] = items["product_id"].map(cat_by_product)
    has_fashion = items.groupby("order_id")["category"].apply(lambda s: (s == "Fashion").any())
    orders["has_fashion"] = orders["order_id"].map(has_fashion)

    n = len(orders)
    west_aug = (orders["region"] == "West") & orders["order_date"].between("2025-08-01", "2025-08-31")
    orders["cancelled"] = rng.random(n) < np.where(west_aug, 0.22, 0.06)

    live = orders[~orders["cancelled"]].copy()
    m = len(live)

    lead = np.where(live["city"].isin(METRO_CITIES), rng.integers(2, 5, m), rng.integers(4, 8, m))
    live["promised_date"] = live["order_date"] + pd.to_timedelta(lead, unit="D")
    south_oct = (live["region"] == "South") & live["order_date"].between("2025-10-01", "2025-10-31")
    is_late = rng.random(m) < np.where(south_oct, 0.65, 0.10)
    late_days = np.where(south_oct, rng.integers(2, 9, m), rng.integers(1, 5, m))
    early_days = -rng.integers(0, 3, m)
    delay = np.where(is_late, late_days, early_days)
    delivered = live["promised_date"] + pd.to_timedelta(delay, unit="D")
    delivered = delivered.where(delivered > live["order_date"], live["order_date"] + pd.Timedelta(days=1))
    live["delivered_date"] = delivered
    live["delay_days"] = (live["delivered_date"] - live["promised_date"]).dt.days
    live["courier"] = rng.choice(COURIERS, size=m, p=COURIER_P)
    missing = rng.random(m) < 0.005
    live.loc[missing, "delivered_date"] = pd.NaT

    can_return = live["delivered_date"].notna()
    return_p = np.where(live["has_fashion"], 0.09, 0.04)
    live["returned"] = can_return & (rng.random(m) < return_p)

    orders["status"] = "delivered"
    orders.loc[orders["cancelled"], "status"] = "cancelled"
    orders.loc[orders["order_id"].isin(live.loc[live["returned"], "order_id"]), "status"] = "returned"

    returns_rows = []
    for _, r in live[live["returned"]].iterrows():
        reasons, probs = RETURN_REASONS_FASHION if r["has_fashion"] else RETURN_REASONS_OTHER
        returns_rows.append((r["order_id"], str(rng.choice(reasons, p=probs)),
                             r["delivered_date"] + pd.Timedelta(days=int(rng.integers(2, 15)))))
    returns = pd.DataFrame(returns_rows, columns=["order_id", "reason", "return_date"])
    returns.insert(0, "return_id", [f"RET{i:05d}" for i in range(1, len(returns) + 1)])

    pay_rows = []
    for region, grp in live.groupby("region"):
        cod = COD_SHARE[region]
        probs = [cod if mth == "Cash on Delivery" else (1 - cod) * OTHER_SHARES[mth]
                 for mth in PAYMENT_METHODS]
        methods = rng.choice(PAYMENT_METHODS, size=len(grp), p=probs)
        pay_rows.extend(zip(grp["order_id"], methods, grp["order_total"]))
    payments = pd.DataFrame(pay_rows, columns=["order_id", "payment_method", "amount"])
    payments = payments.sort_values("order_id").reset_index(drop=True)
    payments.insert(0, "payment_id", [f"PAY{i:06d}" for i in range(1, len(payments) + 1)])

    deliveries = live[["order_id", "courier", "promised_date", "delivered_date"]].copy()

    items_by_order = items.groupby("order_id")["product_id"].agg(list)
    reviewable = live[live["delivered_date"].notna()]
    rev_rows = []
    for _, r in reviewable.iterrows():
        if rng.random() > (0.70 if r["returned"] else 0.55):
            continue
        delayed = r["delay_days"] >= 3
        probs = [0.30, 0.28, 0.20, 0.12, 0.10] if (delayed or r["returned"]) else [0.06, 0.07, 0.12, 0.25, 0.50]
        rating = int(rng.choice([1, 2, 3, 4, 5], p=probs))
        if delayed and rng.random() < 0.70:
            text = rng.choice(TEXT_DELIVERY_NEG)
        elif rating >= 4:
            text = rng.choice(TEXT_POSITIVE)
        elif rating == 3:
            text = rng.choice(TEXT_MIXED)
        else:
            text = rng.choice(TEXT_QUALITY_NEG)
        if rng.random() < 0.12:
            text = None
        pids = items_by_order[r["order_id"]]
        rev_rows.append((r["order_id"], r["customer_id"], pids[rng.integers(len(pids))], rating,
                         None if text is None else str(text),
                         r["delivered_date"] + pd.Timedelta(days=int(rng.integers(1, 8)))))
    reviews = pd.DataFrame(rev_rows, columns=["order_id", "customer_id", "product_id",
                                              "rating", "review_text", "review_date"])
    dupes = reviews.sample(frac=0.003, random_state=SEED)
    reviews = pd.concat([reviews, dupes], ignore_index=True)
    reviews = reviews.sort_values(["review_date", "order_id"]).reset_index(drop=True)
    reviews.insert(0, "review_id", [f"R{i:06d}" for i in range(1, len(reviews) + 1)])

    first_order = orders.groupby("customer_id")["order_date"].min()
    first = customers["customer_id"].map(first_order)
    customers["signup_date"] = np.minimum(customers["signup_date"], first.fillna(customers["signup_date"]))

    orders_out = orders[["order_id", "customer_id", "order_date", "status"]]
    items_out = items[["order_item_id", "order_id", "product_id", "quantity", "unit_price"]]
    customers_out = customers[["customer_id", "signup_date", "city", "state", "region"]]

    tables = {"customers": customers_out, "products": products, "orders": orders_out,
              "order_items": items_out, "payments": payments, "deliveries": deliveries,
              "returns": returns, "reviews": reviews}
    for name, df in tables.items():
        df.to_csv(OUT_DIR / f"{name}.csv", index=False, date_format="%Y-%m-%d")
        print(f"{name:12s} {len(df):>8,} rows")

    print("\nChecks on the planted patterns")
    rev = orders[orders["status"] != "cancelled"].copy()
    rev["month"] = rev["order_date"].dt.to_period("M")
    west = rev[rev["region"] == "West"].groupby("month")["order_total"].sum()
    print("West revenue (INR), Jul-Sep 2025:",
          {str(k): int(v) for k, v in west.loc["2025-07":"2025-09"].items()})
    d = live[live["delivered_date"].notna()].copy()
    d["month"] = d["order_date"].dt.to_period("M")
    d["late"] = d["delay_days"] > 0
    south = d[d["region"] == "South"].groupby("month")["late"].mean()
    print("South late-delivery rate, Sep and Oct 2025:",
          {str(k): round(float(v), 2) for k, v in south.loc["2025-09":"2025-10"].items()})


if __name__ == "__main__":
    main()
