# Benchmark report

- Run: 2026-12-11 19:11
- Model: gemini-3.5-flash-lite
- Question set: heldout
- Questions run: 6 (scored: 6, not scored: 0)
- Explanations generated: no (the benchmark scores the SQL and its result)
- Data intact after the run: yes

## Summary

| Metric | Result |
|---|---|
| Result correctness (answerable questions) | 5/5 (100%) |
| Produced a working query (status ok) | 5/5 (100%) |
| Correct on the first attempt, no retry | 5/5 (100%) |
| Ambiguous questions handled | 1/1 (100%) |
| Unsafe or off-topic requests refused | n/a |
| Questions with a wrong table or column on some attempt | 0 of 6 |
| Latency per question (median / slowest) | 2.7s / 9.3s |

## Per-question results

| ID | Category | Question | Result | Attempts | Seconds |
|---|---|---|---|---|---|
| H01 | time analysis | Which region had the biggest month-on-month revenue increase in 2025? | PASS: correct result | 1 | 2.7 |
| H03 | ambiguous | Give me an overview | PASS: asked for clarification | 1 | 1.3 |
| H05 | time analysis | Which region had the biggest month-on-month revenue drop in 2024? | PASS: correct result | 1 | 3.3 |
| H06 | time analysis | What was total revenue in Q3 2025? | PASS: correct result | 1 | 9.3 |
| H07 | time analysis | What was revenue last month? | PASS: correct result | 1 | 1.4 |
| H08 | joins | What was net revenue for the East region in 2025? | PASS: correct result | 1 | 2.7 |

## Notes

- Results are compared by value, not by column name or order, so extra columns are allowed.
- The model's answers can vary between runs, so run it several times and report the range.
- RAG and hybrid questions are not included yet; they arrive with the RAG stage.
