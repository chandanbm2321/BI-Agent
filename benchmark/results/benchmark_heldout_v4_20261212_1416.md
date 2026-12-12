# Benchmark report

- Run: 2026-12-12 14:16
- Model: gemini-3.5-flash-lite
- Question set: heldout
- Questions run: 7 (scored: 7, not scored: 0)
- Explanations generated: no (the benchmark scores the SQL and its result)
- Data intact after the run: yes

## Summary

| Metric | Result |
|---|---|
| Result correctness (answerable questions) | 5/6 (83%) |
| Produced a working query (status ok) | 6/6 (100%) |
| Correct on the first attempt, no retry | 5/6 (83%) |
| Ambiguous questions handled | 1/1 (100%) |
| Unsafe or off-topic requests refused | n/a |
| Questions with a wrong table or column on some attempt | 0 of 7 |
| Latency per question (median / slowest) | 1.8s / 5.0s |

## Per-question results

| ID | Category | Question | Result | Attempts | Seconds |
|---|---|---|---|---|---|
| H03 | ambiguous | Give me an overview | PASS: asked for clarification | 1 | 1.4 |
| H06 | time analysis | What was total revenue in Q3 2025? | PASS: correct result | 1 | 5.0 |
| H07 | time analysis | What was revenue last month? | PASS: correct result | 1 | 1.2 |
| H08 | joins | What was net revenue for the East region in 2025? | PASS: correct result | 1 | 1.4 |
| H09 | time analysis | Which product category had the biggest month-on-month revenue increase in 2025? | PASS: correct result | 1 | 2.5 |
| H10 | time analysis | Which payment method had the biggest month-on-month revenue drop in 2024? | FAIL: wrong result (row count differs (expected 1, got 0)) | 1 | 2.0 |
| H11 | time analysis | Which state had the biggest month-on-month revenue increase in 2024? | PASS: correct result | 1 | 1.8 |

## Failures to investigate

### H10: Which payment method had the biggest month-on-month revenue drop in 2024?
- Verdict: FAIL: wrong result (row count differs (expected 1, got 0))
- Assumption stated by the model: Revenue means gross revenue (non-cancelled orders). Biggest month-on-month drop means the lowest (most negative) percentage change in 2024.
- SQL the model produced:

```sql
WITH monthly_method_revenue AS (
  SELECT
    p.payment_method,
    CAST(DATE_TRUNC('MONTH', o.order_date) AS DATE) AS month,
    CAST(SUM(oi.quantity * oi.unit_price) AS DECIMAL) AS revenue_inr
  FROM orders AS o
  JOIN payments AS p
    ON o.order_id = p.payment_id
  JOIN order_items AS oi
    ON o.order_id = oi.order_id
  WHERE
    o.status <> 'cancelled'
    AND o.order_date >= '2024-01-01'
    AND o.order_date < '2025-01-01'
  GROUP BY
    p.payment_method,
    DATE_TRUNC('MONTH', o.order_date)
), lagged_revenue AS (
  SELECT
    payment_method,
    month,
    revenue_inr,
    LAG(revenue_inr) OVER (PARTITION BY payment_method ORDER BY month) AS prev_revenue_inr
  FROM monthly_method_revenue
), calculated_drop AS (
  SELECT
    payment_method,
    month,
    revenue_inr,
    prev_revenue_inr,
    ROUND((
      (
        revenue_inr - prev_revenue_inr
      ) / prev_revenue_inr
    ) * 100.0, 2) AS mom_pct
  FROM lagged_revenue
  WHERE
    prev_revenue_inr IS NOT NULL
)
SELECT
  payment_method,
  month,
  revenue_inr,
  prev_revenue_inr,
  mom_pct
FROM calculated_drop
ORDER BY
  mom_pct ASC
LIMIT 1
```


## Notes

- Results are compared by value, not by column name or order, so extra columns are allowed.
- The model's answers can vary between runs, so run it several times and report the range.
- RAG and hybrid questions are not included yet; they arrive with the RAG stage.
