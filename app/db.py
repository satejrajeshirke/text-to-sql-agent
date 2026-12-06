"""Read-only SQLite access with schema introspection and a query time limit."""

from __future__ import annotations

import sqlite3
import time
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from app.sql_guard import validate_sql


@dataclass
class QueryResult:
    sql: str
    columns: list[str]
    rows: list[list]
    elapsed_ms: float


class Database:
    def __init__(self, path: str | Path, max_rows: int = 200, timeout_s: float = 5.0) -> None:
        self.path = Path(path)
        if not self.path.exists():
            raise FileNotFoundError(f"Database not found: {self.path}")
        self.max_rows = max_rows
        self.timeout_s = timeout_s

    def _connect(self) -> sqlite3.Connection:
        # mode=ro: the connection physically cannot write, even if a query slipped past the guard.
        conn = sqlite3.connect(f"file:{self.path.as_posix()}?mode=ro", uri=True)
        deadline = time.monotonic() + self.timeout_s
        conn.set_progress_handler(lambda: 1 if time.monotonic() > deadline else 0, 10_000)
        return conn

    def tables(self) -> list[str]:
        with closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
            ).fetchall()
        return [r[0] for r in rows]

    def describe(self, table: str, sample_rows: int = 3) -> str:
        """CREATE statement plus a few sample rows: the context an LLM needs to write SQL."""
        if table not in self.tables():
            raise ValueError(f"Unknown table: {table}. Available: {', '.join(self.tables())}")
        with closing(self._connect()) as conn:
            ddl = conn.execute(
                "SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (table,)
            ).fetchone()[0]
            cur = conn.execute(f'SELECT * FROM "{table}" LIMIT {int(sample_rows)}')
            cols = [d[0] for d in cur.description]
            samples = cur.fetchall()
        lines = [ddl, f"/* {len(samples)} sample rows:", " | ".join(cols)]
        lines += [" | ".join(str(v) for v in row) for row in samples]
        return "\n".join(lines) + "\n*/"

    def schema_summary(self) -> str:
        return "\n\n".join(self.describe(t, sample_rows=0) for t in self.tables())

    def run(self, sql: str) -> QueryResult:
        safe_sql = validate_sql(sql, max_rows=self.max_rows)
        start = time.perf_counter()
        with closing(self._connect()) as conn:
            try:
                cur = conn.execute(safe_sql)
                columns = [d[0] for d in cur.description or []]
                rows = [list(r) for r in cur.fetchall()]
            except sqlite3.OperationalError as exc:
                if "interrupted" in str(exc):
                    raise TimeoutError(f"Query exceeded {self.timeout_s}s") from exc
                raise
        return QueryResult(safe_sql, columns, rows, round((time.perf_counter() - start) * 1000, 2))
