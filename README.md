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
| Database | PostgreSQL, pgvector (HNSW cosine index), SQLAlchemy, psycopg |
| Data and charts | pandas, numpy, Plotly |
| Interface | Streamlit |
| LLM | Gemini API (`gemini-3.5-flash-lite`, free tier) |
| Embeddings | Gemini API (`gemini-embedding-001`, 768 dimensions) |
| SQL safety | sqlglot (parsing and validation) |
| Testing | pytest, custom SQL and RAG benchmark runners |

## Project structure

```
src/
  app.py                Streamlit app (Auto SQL+RAG / SQL-only Ask tab and Verified Queries tab)
  router_agent.py       Routes questions across SQL, Policy RAG, Review RAG, and Hybrid
  text_to_sql.py        Prompt building, LLM call, validation, retry, explanation
  sql_validator.py      Safety checks on generated SQL
  rag_core.py           Policy chunking, hashing, pgvector formatting, similarity helpers
  rag_retriever.py      pgvector cosine search for policies and SQL-filtered reviews
  build_rag_index.py    Resumable indexer for policy and review embeddings in PostgreSQL
  llm.py                The only file that talks to the LLM and embedding provider
  db.py                 Parameterized read-only query execution with a timeout
  generate_data.py      Creates the synthetic dataset
  generate_reviews.py   Generates varied per-product, per-theme reviews (committed JSON)
  enrich_reviews.py     Replaces template review texts in PostgreSQL with generated reviews
  load_data.py          Creates tables and loads the CSV files
  run_benchmark.py      Runs the Text-to-SQL benchmark and writes a report
  run_rag_benchmark.py  Runs the RAG retrieval and router benchmark
  summarize_runs.py     Combines several Text-to-SQL benchmark runs
  check_llm.py          Tests the API key and lists generation model names
  check_embeddings.py   Tests the API key and lists embedding model names
rag/
  policies/             8 policy Markdown documents (37 section chunks)
  reviews_generated.json 2,880 generated reviews across 60 products and 4 themes
sql/                    Schema, 10 verified queries, and pgvector RAG schema (03_rag_schema.sql)
docs/                   Data dictionary, metric definitions, evaluation report
benchmark/              SQL and RAG benchmark questions; results go in benchmark/results/
tests/                  60 unit tests (SQL validator, RAG, and router)
```

## Setup

You need Python 3.12 or newer, PostgreSQL with the `pgvector` extension, and a free Gemini API key from Google AI Studio.

```
git clone https://github.com/chandanbm2321/BI-Agent.git
cd BI-Agent
python -m venv .venv
.venv\Scripts\activate              # macOS or Linux: source .venv/bin/activate
python -m pip install -r requirements.txt
```

1. In PostgreSQL, create an empty database named `bi_agent` and enable `pgvector`:
   ```sql
   CREATE EXTENSION IF NOT EXISTS vector;
   ```
   On Windows, prebuilt `pgvector` binaries matching PostgreSQL 15–19 are available from [andreiramani/pgvector_pgsql_windows](https://github.com/andreiramani/pgvector_pgsql_windows/releases).
2. Create a file named `.env` in the project folder (copy `.env.example`) and fill in your values:
   ```
   DB_HOST=localhost
   DB_PORT=5432
   DB_NAME=bi_agent
   DB_USER=postgres
   DB_PASSWORD=your_password
   GEMINI_API_KEY=your_key
   GEMINI_MODEL=gemini-3.5-flash-lite
   GEMINI_EMBEDDING_MODEL=gemini-embedding-001   # optional (this is the default)
   ```
   `.env` is ignored by Git. Never commit real keys or passwords.
3. Check the API key, generation model, and embedding model:
   ```
   python src/check_llm.py
   python src/check_embeddings.py
   ```
4. Generate the base data, load it into PostgreSQL, and apply the enriched reviews:
   ```
   python src/generate_data.py
   python src/load_data.py
   python src/enrich_reviews.py
   ```
5. Build the `pgvector` index for policies (37 chunks) and distinct reviews (2,537 texts):
   ```
   python src/build_rag_index.py --delay 62
   ```
   `--delay 62` stays under Gemini's free-tier limit (100 embed texts/min). The script is resumable and skips rows already indexed—do not pass `--rebuild` when resuming after hitting the 1,000/day free-tier cap.

## Run

```
python -m streamlit run src/app.py
```

Try: *What was total revenue in 2025?*, *What is the return window for electronics?*, or
*Did late deliveries increase in South India in October 2025, and what are customers saying?*

## Test and evaluate

```
python -m pytest tests -v                                         # 60 tests (SQL safety, RAG, router)
python src/run_benchmark.py --tag v5 --delay 8                    # core Text-to-SQL benchmark
python src/run_benchmark.py --set heldout --tag v5 --delay 8      # held-out Text-to-SQL benchmark
python src/run_rag_benchmark.py --delay 6 --tag v1                # RAG retrieval & router benchmark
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
