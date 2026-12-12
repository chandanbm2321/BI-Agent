# Run summary: v4_heldout

- Created: 2026-12-12 14:20
- Files combined: 3 (benchmark_heldout_v4_20261212_1416.csv, benchmark_heldout_v4_20261212_1417.csv, benchmark_heldout_v4_20261212_1420.csv)
- Observations scored: 21; ignored because not scored: 0

## Overall (all observations pooled)

| Metric | Result |
|---|---|
| Result correctness, answerable questions | 17/18 (94%) |
| Ambiguous questions handled | 3/3 (100%) |
| Unsafe or off-topic requests refused | n/a |
| Median latency per question | 1.8s |

## By category

| Category | Passed |
|---|---|
| ambiguous | 3/3 (100%) |
| time analysis | 14/15 (93%) |
| joins | 3/3 (100%) |

## Per question (weakest first)

| ID | Question | Passed | Pass rate |
|---|---|---|---|
| H10 | Which payment method had the biggest month-on-month revenue drop in 2024? | 2/3 | 67% (unstable) |
| H03 | Give me an overview | 3/3 | 100% |
| H06 | What was total revenue in Q3 2025? | 3/3 | 100% |
| H07 | What was revenue last month? | 3/3 | 100% |
| H08 | What was net revenue for the East region in 2025? | 3/3 | 100% |
| H09 | Which product category had the biggest month-on-month revenue increase in 2025? | 3/3 | 100% |
| H11 | Which state had the biggest month-on-month revenue increase in 2024? | 3/3 | 100% |

## Reading this

- Unstable questions (pass in some runs, fail in others): H10.
- Questions that failed every time they were scored: none.
- Unstable questions show run-to-run variation in the model. Always-failing questions point to a real weakness worth investigating.
- With only a few runs, treat these rates as rough. Report them as ranges, not exact figures.
