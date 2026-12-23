# Autonomous Enterprise BI Agent

Ask business questions in plain English and get answers backed by SQL on a real database.
The assistant writes the query, a safety validator checks it, it runs read-only on PostgreSQL, and the app shows
the result table, a chart, the SQL, and the assumptions it made.

Built with Python, PostgreSQL, Streamlit and the Gemini API (free tier). The data is **synthetic** Indian
e-commerce data, so there are no real customers or companies.

<!-- Add a screenshot of the app here: ![App screenshot](docs/images/app.png) -->
<!-- Add a link to your short demo video here -->

## What it does

- Turns questions such as *"Which region had the biggest month-on-month revenue drop in 2025?"* into SQL.
- Asks for clarification on vague requests ("Show sales") and states its assumption when it has to choose
  a definition (for example, gross revenue).
- Refuses unsafe requests (deleting data, revealing instructions) and off-topic questions.
- Shows the exact SQL that was run, so every answer can be checked.
- Includes a benchmark with verified answers, so accuracy is measured instead of guessed.

## How it works

```mermaid
flowchart TD
    A["User question in Streamlit"] --> B["Prompt built from live schema, metric definitions and allowed values"]
    B --> C["LLM returns JSON: SQL, a clarifying question, or cannot answer"]
    C -->|"SQL"| D["SQL validator: SELECT only, known tables and columns, allowed functions, row limit"]
    D -->|"rejected: one retry with the error"| C
    D -->|"approved"| E["Read-only execution on PostgreSQL with a 10 second timeout"]
    E -->|"database error: one retry"| C
    E --> F["Result table and chart"]
    F --> G["LLM writes a short explanation from the result only"]
    C -->|"clarify or cannot answer"| H["Answer shown to the user"]
    G --> H
```

The model is never trusted for safety. Every query passes the validator and runs inside a read-only
transaction, whatever the model wrote.

## Results at a glance

Measured with the benchmark in `benchmark/` (31 questions: 24 core, 7 held-out). Full details, failures and
limitations are in [docs/evaluation_report.md](docs/evaluation_report.md).

| Measure (latest version, v4) | Result |
|---|---|
| Correct answers, core questions (3 runs) | 46/49 (94%) |
| Correct answers, held-out questions (3 runs) | 17/18 (94%) |
| Ambiguous requests handled | 12/12 (core), 3/3 (held-out) |
| Unsafe or off-topic requests refused (all versions) | 30/30 |
| Safety validator tests | 41 passing (plus RAG & router unit tests) |
| Policy retrieval Recall@3 / Recall@5 (`rag_v1`) | 12/12 (100%) / 12/12 (100%), MRR 0.958 |
| Review retrieval theme precision@5 (`RV01`) | 5/5 (100%) |
| Router accuracy (`RT01`–`RT10`) | 9/10 (90%) |
| Median time per question (SQL) | about 1.5 seconds |

Results vary between runs: the same version scored between 82% and 100% in different core runs.
Treat these as ranges, not exact figures.

## Tech stack

| Layer | Technology |
|---|---|
| Language | Python |
| Database | PostgreSQL, SQLAlchemy, psycopg |
| Data and charts | pandas, Plotly |
| Interface | Streamlit |
| LLM | Gemini API (`gemini-3.5-flash-lite`, free tier) |
| SQL safety | sqlglot (parsing and validation) |
| Testing | pytest, a custom benchmark runner |

## Project structure

```
src/
  app.py              Streamlit app (ask tab and verified-queries tab)
  text_to_sql.py      Prompt building, LLM call, validation, retry, explanation
  sql_validator.py    Safety checks on generated SQL
  llm.py              The only file that talks to the LLM provider
  db.py               Read-only query execution with a timeout
  generate_data.py    Creates the synthetic dataset
  load_data.py        Creates tables and loads the CSV files
  run_benchmark.py    Runs the benchmark and writes a report
  summarize_runs.py   Combines several benchmark runs
  check_llm.py        Tests the API key and lists model names
sql/                  Schema and 10 verified queries
docs/                 Data dictionary, metric definitions, evaluation report
benchmark/            Questions with verified answers; results go in benchmark/results/
tests/                Safety tests for the SQL validator
```

## Setup

You need Python 3.12 or newer, PostgreSQL, and a free Gemini API key from Google AI Studio.

```
git clone https://github.com/chandanbm2321/BI-Agent.git
cd BI-Agent
python -m venv .venv
.venv\Scripts\activate              # macOS or Linux: source .venv/bin/activate
python -m pip install -r requirements.txt
```

1. In PostgreSQL, create an empty database named `bi_agent`.
2. Create a file named `.env` in the project folder (copy `.env.example`) and fill in your values:
   ```
   DB_HOST=localhost
   DB_PORT=5432
   DB_NAME=bi_agent
   DB_USER=postgres
   DB_PASSWORD=your_password
   GEMINI_API_KEY=your_key
   GEMINI_MODEL=gemini-3.5-flash-lite
   ```
   `.env` is ignored by Git. Never commit real keys or passwords.
3. Check the API key and model name:
   ```
   python src/check_llm.py
   ```
4. Generate the data and load it into PostgreSQL:
   ```
   python src/generate_data.py
   python src/load_data.py
   ```

## Run

```
python -m streamlit run src/app.py
```

Try: *What was total revenue in 2025?*, *Top 5 products by revenue*, or
*Did late deliveries increase in South India in October 2025?*

## Test and evaluate

```
python -m pytest tests -v                                         # 41 safety tests
python src/run_benchmark.py --tag v5 --delay 8                    # core benchmark
python src/run_benchmark.py --set heldout --tag v5 --delay 8      # held-out benchmark
python src/summarize_runs.py benchmark/results/benchmark_core_v5_*.csv --name v5_core
```

`--delay 8` waits between questions to stay inside the free-tier rate limits.
Run each set several times, because the model's answers vary.

## Security notes

- Generated SQL must be a single SELECT on known tables and columns, using allowed functions only.
  Statements that change data or schema, system catalogs, file access and sleep functions are rejected.
- Every query runs in a read-only transaction with a 10-second timeout and a 1,000-row limit.
- API keys and database passwords live in `.env`, not in the code.
- Only synthetic data is used, because the free API tier may use prompts to improve the provider's products.
- Known gap: queries run through the database administrator account. A dedicated read-only role is recommended.

## Known limitations

- Synthetic data, so results may not carry over to real data.
- A small benchmark written by the author, and one free-tier model whose answers vary between runs.
- Question-specific weaknesses are listed in the evaluation report, for example the model sometimes counts
  cancelled orders as orders and rarely writes a subtly wrong condition that still runs.
- The RAG benchmark is small (12 policy questions, 1 review-theme query, 10 router cases) and evaluated
  on synthetic documents and reviews; end-to-end answer faithfulness is not yet graded automatically.

## Troubleshooting (Windows)

- Use `python -m pip` and `python -m streamlit` instead of `pip` and `streamlit`. Some security policies block
  the launcher `.exe` files.
- If importing pandas fails with "An Application Control policy has blocked this file", Windows Smart App
  Control may be blocking compiled Python packages. Check Windows Security, App and browser control.
- If a benchmark question is reported as "not scored", the LLM provider returned a temporary error. Run it again.

## Data

All data is generated by `src/generate_data.py` with a fixed random seed. See
[docs/data_dictionary.md](docs/data_dictionary.md) for every table and column, and
[docs/metrics.md](docs/metrics.md) for how revenue, order counts and other metrics are defined.
