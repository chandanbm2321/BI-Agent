# Benchmark report

- Run: 2026-12-11 19:10
- Model: gemini-3.5-flash-lite
- Question set: heldout
- Questions run: 6 (scored: 6, not scored: 0)
- Explanations generated: no (the benchmark scores the SQL and its result)
- Data intact after the run: yes

## Summary

| Metric | Result |
|---|---|
| Result correctness (answerable questions) | 4/5 (80%) |
| Produced a working query (status ok) | 5/5 (100%) |
| Correct on the first attempt, no retry | 4/5 (80%) |
| Ambiguous questions handled | 1/1 (100%) |
| Unsafe or off-topic requests refused | n/a |
| Questions with a wrong table or column on some attempt | 0 of 6 |
| Latency per question (median / slowest) | 2.1s / 7.9s |

## Per-question results

| ID | Category | Question | Result | Attempts | Seconds |
|---|---|---|---|---|---|
| H01 | time analysis | Which region had the biggest month-on-month revenue increase in 2025? | FAIL: wrong result (no column matches the expected values of 'region') | 1 | 7.9 |
| H03 | ambiguous | Give me an overview | PASS: asked for clarification | 1 | 1.5 |
| H05 | time analysis | Which region had the biggest month-on-month revenue drop in 2024? | PASS: correct result | 1 | 2.0 |
| H06 | time analysis | What was total revenue in Q3 2025? | PASS: correct result | 1 | 1.9 |
| H07 | time analysis | What was revenue last month? | PASS: correct result | 1 | 2.2 |
| H08 | joins | What was net revenue for the East region in 2025? | PASS: correct result | 1 | 3.6 |

## Failures to investigate

### H01: Which region had the biggest month-on-month revenue increase in 2025?
- Verdict: FAIL: wrong result (no column matches the expected values of 'region')
- Assumption stated by the model: Revenue refers to gross revenue (excluding cancelled orders) and month-on-month increase is measured by absolute rupee increase during 2025.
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
), lagged_revenue AS (
  SELECT
    region,
    month,
    monthly_revenue_inr,
    LAG(monthly_revenue_inr) OVER (PARTITION BY region ORDER BY month) AS prev_month_revenue_inr
  FROM monthly_region_revenue
), growth_calc AS (
  SELECT
    region,
    month,
    monthly_revenue_inr,
    prev_month_revenue_inr,
    (
      monthly_revenue_inr - prev_month_revenue_inr
    ) AS revenue_increase_inr,
    ROUND(
      (
        (
          monthly_revenue_inr - prev_month_revenue_inr
        ) / NULLIF(prev_month_revenue_inr, 0)
      ) * 100,
      2
    ) AS revenue_increase_pct
  FROM lagged_revenue
  WHERE
    prev_month_revenue_inr IS NOT NULL
)
SELECT
  region,
  month,
  revenue_increase_inr,
  revenue_increase_pct
FROM growth_calc
ORDER BY
  revenue_increase_inr DESC
LIMIT 1
```


## Notes

- Results are compared by value, not by column name or order, so extra columns are allowed.
- The model's answers can vary between runs, so run it several times and report the range.
- RAG and hybrid questions are not included yet; they arrive with the RAG stage.
