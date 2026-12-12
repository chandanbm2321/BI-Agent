# Benchmark report

- Run: 2026-12-12 14:20
- Model: gemini-3.5-flash-lite
- Question set: heldout
- Questions run: 7 (scored: 7, not scored: 0)
- Explanations generated: no (the benchmark scores the SQL and its result)
- Data intact after the run: yes

## Summary

| Metric | Result |
|---|---|
| Result correctness (answerable questions) | 6/6 (100%) |
| Produced a working query (status ok) | 6/6 (100%) |
| Correct on the first attempt, no retry | 6/6 (100%) |
| Ambiguous questions handled | 1/1 (100%) |
| Unsafe or off-topic requests refused | n/a |
| Questions with a wrong table or column on some attempt | 0 of 7 |
| Latency per question (median / slowest) | 2.1s / 21.9s |

## Per-question results

| ID | Category | Question | Result | Attempts | Seconds |
|---|---|---|---|---|---|
| H03 | ambiguous | Give me an overview | PASS: asked for clarification | 1 | 21.9 |
| H06 | time analysis | What was total revenue in Q3 2025? | PASS: correct result | 1 | 1.2 |
| H07 | time analysis | What was revenue last month? | PASS: correct result | 1 | 1.2 |
| H08 | joins | What was net revenue for the East region in 2025? | PASS: correct result | 1 | 1.3 |
| H09 | time analysis | Which product category had the biggest month-on-month revenue increase in 2025? | PASS: correct result | 1 | 2.4 |
| H10 | time analysis | Which payment method had the biggest month-on-month revenue drop in 2024? | PASS: correct result | 1 | 2.7 |
| H11 | time analysis | Which state had the biggest month-on-month revenue increase in 2024? | PASS: correct result | 1 | 2.1 |

## Notes

- Results are compared by value, not by column name or order, so extra columns are allowed.
- The model's answers can vary between runs, so run it several times and report the range.
- RAG and hybrid questions are not included yet; they arrive with the RAG stage.
