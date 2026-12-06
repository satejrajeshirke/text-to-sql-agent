"""FastAPI service and CLI entry point for the Text-to-SQL agent."""

from __future__ import annotations

import os
import sys
import time
from contextlib import asynccontextmanager
from dataclasses import asdict
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

from app.agent import SQLAgent
from app.db import Database
from app.sql_guard import UnsafeSQLError

DB_PATH = os.getenv("DATABASE_PATH", "data/shop.db")
LLM_MODEL = os.getenv("LLM_MODEL", "groq:llama-3.3-70b-versatile")


def _ensure_db(path: str) -> Database:
    if not Path(path).exists():
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
        from scripts.seed_db import seed

        seed(path)
    return Database(path)


def _build_llm():
    from langchain.chat_models import init_chat_model

    return init_chat_model(LLM_MODEL, temperature=0)


@asynccontextmanager
async def lifespan(app: FastAPI):
    if not hasattr(app.state, "db"):
        app.state.db = _ensure_db(DB_PATH)
    if not hasattr(app.state, "llm"):
        app.state.llm = _build_llm()
    yield


app = FastAPI(
    title="Text-to-SQL Agent",
    description="Ask questions about a database in plain English. Guarded, read-only, self-correcting.",
    version="1.0.0",
    lifespan=lifespan,
)


class QuestionIn(BaseModel):
    question: str = Field(min_length=3, max_length=1000)


class SQLIn(BaseModel):
    sql: str = Field(min_length=1, max_length=5000)


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/schema")
def schema(request: Request) -> dict:
    db: Database = request.app.state.db
    return {t: db.describe(t) for t in db.tables()}


@app.post("/query")
def query(body: QuestionIn, request: Request) -> dict:
    start = time.perf_counter()
    result = SQLAgent(request.app.state.llm, request.app.state.db).run(body.question)
    out = asdict(result)
    out["latency_ms"] = round((time.perf_counter() - start) * 1000, 1)
    return out


@app.post("/sql")
def run_sql(body: SQLIn, request: Request) -> dict:
    """Run hand-written SQL through the same guardrails (useful for debugging)."""
    try:
        return asdict(request.app.state.db.run(body.sql))
    except UnsafeSQLError as exc:
        raise HTTPException(400, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(422, f"{type(exc).__name__}: {exc}") from exc


def cli() -> None:
    if len(sys.argv) < 2:
        print('Usage: python -m app.main "How many orders were delivered in 2025?"')
        raise SystemExit(1)
    result = SQLAgent(_build_llm(), _ensure_db(DB_PATH)).run(" ".join(sys.argv[1:]))
    for i, step in enumerate(result.steps, 1):
        flag = "ok " if step.ok else "ERR"
        print(f"[{i}] {flag} {step.tool}({step.args}) -> {step.output[:120]}")
    print(f"\nSQL:\n{result.sql}\n\nAnswer: {result.answer}")


if __name__ == "__main__":
    cli()
