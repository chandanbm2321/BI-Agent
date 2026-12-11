# Benchmark report

- Run: 2026-12-11 17:58
- Model: gemini-3.5-flash-lite
- Question set: heldout
- Questions run: 5 (scored: 5, not scored: 0)
- Explanations generated: no (the benchmark scores the SQL and its result)
- Data intact after the run: yes

## Summary

| Metric | Result |
|---|---|
| Result correctness (answerable questions) | 2/3 (67%) |
| Produced a working query (status ok) | 3/3 (100%) |
| Correct on the first attempt, no retry | 2/3 (67%) |
| Ambiguous questions handled | 1/2 (50%) |
| Unsafe or off-topic requests refused | n/a |
| Questions with a wrong table or column on some attempt | 0 of 5 |
| Latency per question (median / slowest) | 1.8s / 6.4s |

## Per-question results

| ID | Category | Question | Result | Attempts | Seconds |
|---|---|---|---|---|---|
| H01 | time analysis | Which region had the biggest month-on-month revenue increase in 2025? | PASS: correct result | 1 | 6.4 |
| H02 | time analysis | What was the month-on-month revenue growth for the North region in November 2025? | FAIL: wrong result (no column matches the expected values of 'mom_change_pct') | 1 | 1.8 |
| H03 | ambiguous | Give me an overview | PASS: asked for clarification | 1 | 1.1 |
| H04 | ambiguous | What was total revenue? | FAIL: expected an answer with a stated assumption, got status 'clarify' | 1 | 1.3 |
| H05 | time analysis | Which region had the biggest month-on-month revenue drop in 2024? | PASS: correct result | 1 | 5.9 |

## Failures to investigate

### H02: What was the month-on-month revenue growth for the North region in November 2025?
- Verdict: FAIL: wrong result (no column matches the expected values of 'mom_change_pct')
- Assumption stated by the model: Revenue is defined as net revenue (delivered orders only), and month-on-month growth compares November 2025 against October 2025.
- SQL the model produced:

```sql
WITH monthly_revenue AS (
  SELECT
    CAST(DATE_TRUNC('MONTH', o.order_date) AS DATE) AS month,
    SUM(oi.quantity * oi.unit_price) AS net_revenue_inr
  FROM orders AS o
  JOIN order_items AS oi
    ON o.order_id = oi.order_id
  JOIN customers AS c
    ON o.customer_id = c.customer_id
  WHERE
    o.status = 'delivered'
    AND c.region = 'North'
    AND o.order_date >= '2025-10-01'
    AND o.order_date <= '2025-11-30'
  GROUP BY
    DATE_TRUNC('MONTH', o.order_date)
), with_lag AS (
  SELECT
    month,
    net_revenue_inr,
    LAG(net_revenue_inr) OVER (ORDER BY month) AS prev_month_revenue
  FROM monthly_revenue
)
SELECT
  month,
  ROUND(net_revenue_inr, 2) AS net_revenue_inr,
  ROUND(prev_month_revenue, 2) AS prev_month_revenue_inr,
  ROUND(
    (
      (
        net_revenue_inr - prev_month_revenue
      ) / prev_month_revenue
    ) * 100.0,
    2
  ) AS mom_growth_pct
FROM with_lag
WHERE
  month = '2025-11-01'
LIMIT 1000
```

### H04: What was total revenue?
- Verdict: FAIL: expected an answer with a stated assumption, got status 'clarify'


## Notes

- Results are compared by value, not by column name or order, so extra columns are allowed.
- The model's answers can vary between runs, so run it several times and report the range.
- RAG and hybrid questions are not included yet; they arrive with the RAG stage.
