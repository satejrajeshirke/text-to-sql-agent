"""Tool-calling Text-to-SQL agent with self-correction.

The loop is written by hand (rather than hidden in a framework helper) so every step,
including failed queries and the retries that fix them, is recorded in a trace.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import BaseTool, tool

from app.db import Database, QueryResult

SYSTEM_PROMPT = """You are a senior data analyst working with a SQLite database.
Tables: {tables}

How to work:
1. Call describe_table for every table you need before writing SQL. Never guess column names.
2. Call run_sql with ONE read-only SELECT query. Prefer explicit JOINs and column aliases.
3. If run_sql returns an ERROR, read it, fix the query and try again.
4. When you have the data, answer the question in plain English in 1-3 sentences,
   quoting the key numbers. Do not invent numbers that are not in the query result."""


@dataclass
class Step:
    tool: str
    args: dict
    output: str
    ok: bool


@dataclass
class AgentResult:
    answer: str
    sql: str | None
    columns: list[str] = field(default_factory=list)
    rows: list[list] = field(default_factory=list)
    steps: list[Step] = field(default_factory=list)
    corrections: int = 0


def build_tools(db: Database, state: dict) -> list[BaseTool]:
    @tool
    def list_tables() -> str:
        """List all tables in the database."""
        return ", ".join(db.tables())

    @tool
    def describe_table(table: str) -> str:
        """Show the CREATE TABLE statement and 3 sample rows for a table."""
        return db.describe(table)

    @tool
    def run_sql(query: str) -> str:
        """Execute one read-only SQLite SELECT query and return the result as JSON."""
        result: QueryResult = db.run(query)
        state["last_result"] = result
        preview = result.rows[:50]
        return json.dumps(
            {"columns": result.columns, "rows": preview, "row_count": len(result.rows)},
            default=str,
        )

    return [list_tables, describe_table, run_sql]


class SQLAgent:
    def __init__(self, llm: BaseChatModel, db: Database, max_steps: int = 8) -> None:
        self.db = db
        self.llm = llm
        self.max_steps = max_steps

    def run(self, question: str) -> AgentResult:
        state: dict = {}
        tools = {t.name: t for t in build_tools(self.db, state)}
        llm = self.llm.bind_tools(list(tools.values()))
        messages: list[BaseMessage] = [
            SystemMessage(SYSTEM_PROMPT.format(tables=", ".join(self.db.tables()))),
            HumanMessage(question),
        ]
        steps: list[Step] = []
        corrections = 0
        answer = "I could not answer this within the step limit."

        for _ in range(self.max_steps):
            ai: AIMessage = llm.invoke(messages)
            messages.append(ai)
            if not ai.tool_calls:
                answer = str(ai.content).strip()
                break
            for call in ai.tool_calls:
                fn = tools.get(call["name"])
                try:
                    if fn is None:
                        raise ValueError(f"Unknown tool {call['name']}")
                    output, ok = str(fn.invoke(call["args"])), True
                except Exception as exc:  # errors go back to the model so it can self-correct
                    output, ok = f"ERROR: {type(exc).__name__}: {exc}", False
                    if call["name"] == "run_sql":
                        corrections += 1
                steps.append(Step(call["name"], call["args"], output[:2000], ok))
                messages.append(ToolMessage(output, tool_call_id=call["id"]))

        last: QueryResult | None = state.get("last_result")
        return AgentResult(
            answer=answer,
            sql=last.sql if last else None,
            columns=last.columns if last else [],
            rows=last.rows if last else [],
            steps=steps,
            corrections=corrections,
        )
