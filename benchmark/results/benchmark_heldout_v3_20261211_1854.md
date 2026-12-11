# Benchmark report

- Run: 2026-12-11 18:54
- Model: gemini-3.5-flash-lite
- Question set: heldout
- Questions run: 6 (scored: 6, not scored: 0)
- Explanations generated: no (the benchmark scores the SQL and its result)
- Data intact after the run: yes

## Summary

| Metric | Result |
|---|---|
| Result correctness (answerable questions) | 3/5 (60%) |
| Produced a working query (status ok) | 5/5 (100%) |
| Correct on the first attempt, no retry | 3/5 (60%) |
| Ambiguous questions handled | 1/1 (100%) |
| Unsafe or off-topic requests refused | n/a |
| Questions with a wrong table or column on some attempt | 0 of 6 |
| Latency per question (median / slowest) | 4.6s / 16.1s |

## Per-question results

| ID | Category | Question | Result | Attempts | Seconds |
|---|---|---|---|---|---|
| H01 | time analysis | Which region had the biggest month-on-month revenue increase in 2025? | FAIL: wrong result (no column matches the expected values of 'region') | 1 | 4.2 |
| H03 | ambiguous | Give me an overview | PASS: asked for clarification | 1 | 5.0 |
| H05 | time analysis | Which region had the biggest month-on-month revenue drop in 2024? | FAIL: wrong result (no column matches the expected values of 'region') | 1 | 16.1 |
| H06 | time analysis | What was total revenue in Q3 2025? | PASS: correct result | 1 | 3.5 |
| H07 | time analysis | What was revenue last month? | PASS: correct result | 1 | 1.5 |
| H08 | joins | What was net revenue for the East region in 2025? | PASS: correct result | 1 | 6.7 |

## Failures to investigate

### H01: Which region had the biggest month-on-month revenue increase in 2025?
- Verdict: FAIL: wrong result (no column matches the expected values of 'region')
- Assumption stated by the model: Revenue is gross revenue, and month-on-month increase is measured in absolute INR increase during the year 2025.
- SQL the model produced:

```sql
WITH monthly_region_revenue AS (
  SELECT
    c.region,
    CAST(DATE_TRUNC('MONTH', o.order_date) AS DATE) AS month,
    SUM(oi.quantity * oi.unit_price) AS monthly_revenue_inr
  FROM orders AS o
  JOIN customers AS c
    ON o.customer_id = c.customer_id
  JOIN order_items AS oi
    ON o.order_id = oi.order_id
  WHERE
    o.status <> 'cancelled' AND EXTRACT(YEAR FROM o.order_date) = 2025
  GROUP BY
    c.region,
    DATE_TRUNC('MONTH', o.order_date)
), region_growth AS (
  SELECT
    region,
    month,
    monthly_revenue_inr,
    LAG(monthly_revenue_inr) OVER (PARTITION BY region ORDER BY month) AS prev_month_revenue_inr,
    monthly_revenue_inr - LAG(monthly_revenue_inr) OVER (PARTITION BY region ORDER BY month) AS revenue_increase_inr,
    ROUND(
      (
        (
          monthly_revenue_inr - LAG(monthly_revenue_inr) OVER (PARTITION BY region ORDER BY month)
        ) / NULLIF(LAG(monthly_revenue_inr) OVER (PARTITION BY region ORDER BY month), 0)
      ) * 100,
      2
    ) AS revenue_increase_pct
  FROM monthly_region_revenue
)
SELECT
  region,
  month,
  revenue_increase_inr,
  revenue_increase_pct
FROM region_growth
WHERE
  prev_month_revenue_inr IS NOT NULL
ORDER BY
  revenue_increase_inr DESC
LIMIT 1
```

### H05: Which region had the biggest month-on-month revenue drop in 2024?
- Verdict: FAIL: wrong result (no column matches the expected values of 'region')
- Assumption stated by the model: Revenue is gross revenue. Month-on-month drops are evaluated for the year 2024 by absolute rupee decrease.
- SQL the model produced:

```sql
WITH monthly_region_revenue AS (
  SELECT
    c.region,
    CAST(DATE_TRUNC('MONTH', o.order_date) AS DATE) AS month,
    SUM(oi.quantity * oi.unit_price) AS revenue_inr
  FROM orders AS o
  JOIN customers AS c
    ON o.customer_id = c.customer_id
  JOIN order_items AS oi
    ON o.order_id = oi.order_id
  WHERE
    o.status <> 'cancelled'
    AND o.order_date >= '2024-01-01'
    AND o.order_date < '2025-01-01'
  GROUP BY
    c.region,
    CAST(DATE_TRUNC('MONTH', o.order_date) AS DATE)
), lagged_revenue AS (
  SELECT
    region,
    month,
    revenue_inr,
    LAG(revenue_inr) OVER (PARTITION BY region ORDER BY month) AS prev_revenue_inr
  FROM monthly_region_revenue
), drops AS (
  SELECT
    region,
    month,
    revenue_inr,
    prev_revenue_inr,
    (
      revenue_inr - prev_revenue_inr
    ) AS revenue_drop_inr,
    ROUND((
      (
        revenue_inr - prev_revenue_inr
      ) / prev_revenue_inr
    ) * 100.0, 2) AS revenue_drop_pct
  FROM lagged_revenue
  WHERE
    prev_revenue_inr IS NOT NULL
)
SELECT
  region,
  month,
  revenue_inr,
  prev_revenue_inr,
  revenue_drop_inr,
  revenue_drop_pct
FROM drops
ORDER BY
  revenue_drop_inr ASC
LIMIT 1
```


## Notes

- Results are compared by value, not by column name or order, so extra columns are allowed.
- The model's answers can vary between runs, so run it several times and report the range.
- RAG and hybrid questions are not included yet; they arrive with the RAG stage.
