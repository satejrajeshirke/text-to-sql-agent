"""Guardrails that every LLM-written SQL statement must pass before it touches the database.

Defence in depth: this validator is the first layer; the database connection itself is also
opened read-only (see app/db.py), so a bypass here still cannot modify data.
"""

from __future__ import annotations

import re

FORBIDDEN = (
    "insert", "update", "delete", "drop", "alter", "create", "replace", "truncate",
    "attach", "detach", "pragma", "vacuum", "reindex", "grant", "revoke", "merge",
    "load_extension",
)
_FORBIDDEN_RE = re.compile(r"\b(" + "|".join(FORBIDDEN) + r")\b", re.IGNORECASE)
_LINE_COMMENT_RE = re.compile(r"--[^\n]*")
_BLOCK_COMMENT_RE = re.compile(r"/\*.*?\*/", re.DOTALL)
_STRING_RE = re.compile(r"'(?:[^']|'')*'")
_LIMIT_RE = re.compile(r"\blimit\s+(\d+)", re.IGNORECASE)
_FENCE_RE = re.compile(r"^```(?:sql)?\s*|\s*```$", re.IGNORECASE)


class UnsafeSQLError(ValueError):
    """Raised when a statement is not a single read-only query."""


def _strip_comments(sql: str) -> str:
    return _LINE_COMMENT_RE.sub(" ", _BLOCK_COMMENT_RE.sub(" ", sql))


def validate_sql(sql: str, max_rows: int = 200) -> str:
    """Return a cleaned, row-limited SELECT statement or raise UnsafeSQLError."""
    cleaned = _FENCE_RE.sub("", sql.strip()).strip()
    cleaned = _strip_comments(cleaned).strip().rstrip(";").strip()
    if not cleaned:
        raise UnsafeSQLError("Empty query")

    # Look at the statement with string literals blanked out, so keywords or semicolons
    # inside quoted values ('drop table' as a product name) are not misread.
    skeleton = _STRING_RE.sub("''", cleaned)
    if ";" in skeleton:
        raise UnsafeSQLError("Only a single statement is allowed")
    first_word = skeleton.split(None, 1)[0].lower()
    if first_word not in ("select", "with"):
        raise UnsafeSQLError("Only SELECT queries (optionally with CTEs) are allowed")
    match = _FORBIDDEN_RE.search(skeleton)
    if match:
        raise UnsafeSQLError(f"Forbidden keyword: {match.group(1).upper()}")

    limits = _LIMIT_RE.findall(skeleton)
    if not limits:
        cleaned = f"{cleaned}\nLIMIT {max_rows}"
    elif int(limits[-1]) > max_rows:
        # Wrap instead of rewriting, so a LIMIT inside a subquery or string is never edited.
        cleaned = f"SELECT * FROM (\n{cleaned}\n) LIMIT {max_rows}"
    return cleaned
