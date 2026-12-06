# Text-to-SQL Agent

![CI](https://github.com/satejrajeshirke/text-to-sql-agent/actions/workflows/ci.yml/badge.svg)
![Python](https://img.shields.io/badge/python-3.11%20%7C%203.12-blue)
![LangChain](https://img.shields.io/badge/LangChain-tool%20calling-1C3C3C)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)

Ask a database questions in plain English. A **LangChain tool-calling agent** inspects the schema, writes SQL, runs it through **guardrails**, **retries when a query fails**, and answers with the numbers it found.

```
Q: Which city has the most delivered orders?

[1] ok  describe_table({'table': 'customers'})
[2] ok  describe_table({'table': 'orders'})
[3] ERR run_sql(... WHERE o.state = 'delivered' ...) -> no such column: o.state
[4] ok  run_sql(... WHERE o.status = 'delivered' GROUP BY c.city ORDER BY n DESC LIMIT 1)

Answer: Pune has the most delivered orders (68).
```
*(Illustrative trace. The exact steps and numbers depend on the model.)*

## Why it is safe to point at a database

LLM-written SQL is untrusted input, so the agent has two independent layers of protection:

1. **SQL guard (`app/sql_guard.py`)** allows exactly one `SELECT` or `WITH` statement and rejects `DROP`, `DELETE`, `UPDATE`, `PRAGMA`, `ATTACH` and similar keywords. It ignores keywords that appear inside string literals, strips comments and markdown fences, and caps the row count with `LIMIT`.
2. **Read-only connection (`app/db.py`)** opens SQLite with `mode=ro`, so even a query that got past the guard cannot write. A progress-handler **timeout** stops runaway queries.

## How the agent works

The tool loop in `app/agent.py` is written by hand rather than hidden behind a framework helper, so every step is traceable:

| Tool | Purpose |
|---|---|
| `list_tables` | Discover tables |
| `describe_table` | `CREATE TABLE` DDL plus 3 sample rows, so the model never guesses columns |
| `run_sql` | Execute through the guard and read-only connection, returning JSON |

When a tool fails, the error message goes back to the model as a `ToolMessage` and the model fixes its query. The API reports how many corrections were needed (`corrections`), along with the final SQL, the result rows and the full step trace.

Works with any LangChain chat model that supports tool calling: Groq Llama, Gemini, GPT or Claude (`LLM_MODEL=anthropic:claude-sonnet-5-5`).

## Quick start

```bash
pip install -r requirements.txt
python scripts/seed_db.py data/shop.db        # sample e-commerce DB: 120 customers, 600 orders
cp .env.example .env                           # set GROQ_API_KEY (free tier) or another provider

# CLI
python -m app.main "Top 3 product categories by revenue in 2025?"

# API
uvicorn app.main:app --reload                  # http://localhost:8000/docs
curl -X POST localhost:8000/query -H "Content-Type: application/json" \
     -d '{"question": "Average order value by city?"}'
```

### Endpoints

| Method | Path | Description |
|---|---|---|
| `POST` | `/query` | Natural-language question. Returns answer, SQL, rows, step trace and corrections. |
| `POST` | `/sql` | Run hand-written SQL through the same guardrails |
| `GET` | `/schema` | DDL and sample rows for every table |
| `GET` | `/health` | Liveness |

### Docker

```bash
docker build -t text-to-sql-agent .
docker run -p 8000:8000 --env-file .env text-to-sql-agent
```

## Sample database

`scripts/seed_db.py` builds a deterministic e-commerce schema with `customers`, `products`, `orders` (statuses: delivered, shipped, cancelled, returned) and `order_items`. To use your own SQLite file, set `DATABASE_PATH`.

## Tests

```bash
pytest -q   # 30 tests, offline
```

A scripted fake chat model drives the real tool loop, so the tests cover the happy path, **self-correction after a SQL error**, **blocked destructive SQL**, the step limit, the read-only connection and every API route, without calling an LLM.

## Project layout

```
app/sql_guard.py   Validation: single read-only statement, row cap
app/db.py          Read-only SQLite, schema introspection, timeout
app/agent.py       Tool-calling loop with self-correction and trace
app/main.py        FastAPI routes and CLI
scripts/seed_db.py Sample database generator
```

## License

MIT
