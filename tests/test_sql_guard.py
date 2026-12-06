import pytest

from app.sql_guard import UnsafeSQLError, validate_sql


@pytest.mark.parametrize(
    "sql",
    [
        "DROP TABLE customers",
        "DELETE FROM orders",
        "UPDATE products SET price_inr = 0",
        "INSERT INTO customers VALUES (1)",
        "SELECT 1; DROP TABLE customers",
        "PRAGMA table_info(customers)",
        "ATTACH DATABASE 'x.db' AS x",
        "WITH x AS (SELECT 1) DELETE FROM orders",
        "SELECT * FROM t /* hidden */ ; DELETE FROM t",
        "",
        "   -- only a comment",
    ],
)
def test_rejects_unsafe_statements(sql):
    with pytest.raises(UnsafeSQLError):
        validate_sql(sql)


def test_allows_select_and_adds_limit():
    assert validate_sql("SELECT name FROM customers").endswith("LIMIT 200")


def test_allows_cte():
    out = validate_sql("WITH t AS (SELECT 1 AS x) SELECT x FROM t", max_rows=10)
    assert out.startswith("WITH") and out.endswith("LIMIT 10")


def test_keeps_small_limit():
    assert validate_sql("SELECT * FROM orders LIMIT 5", max_rows=100) == "SELECT * FROM orders LIMIT 5"


def test_caps_large_limit_by_wrapping():
    out = validate_sql("SELECT * FROM orders LIMIT 100000", max_rows=100)
    assert out.startswith("SELECT * FROM (") and out.endswith("LIMIT 100")


def test_keywords_inside_string_literals_are_allowed():
    sql = "SELECT * FROM products WHERE name = 'drop; delete me'"
    assert validate_sql(sql).startswith(sql)


def test_strips_markdown_fences_and_trailing_semicolon():
    assert validate_sql("```sql\nSELECT 1;\n```", max_rows=5) == "SELECT 1\nLIMIT 5"


def test_column_named_like_keyword_substring_is_fine():
    # "created_at"/"updated" contain forbidden words only as substrings.
    assert validate_sql("SELECT updated_count, created_at FROM t")
