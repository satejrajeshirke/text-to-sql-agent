import sqlite3

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

from app.agent import SQLAgent
from app.main import app
from app.sql_guard import UnsafeSQLError
from tests.conftest import ScriptedToolModel, tool_call


# ------------------------------------------------------------------ database
def test_tables_and_describe(db):
    assert db.tables() == ["customers", "order_items", "orders", "products"]
    desc = db.describe("products")
    assert "CREATE TABLE products" in desc and "sample rows" in desc


def test_describe_unknown_table(db):
    with pytest.raises(ValueError, match="Unknown table"):
        db.describe("users")


def test_run_applies_row_cap(db):
    result = db.run("SELECT * FROM order_items")
    assert len(result.rows) == 50 and result.columns[0] == "id"


def test_connection_is_read_only_even_without_guard(db):
    conn = db._connect()
    with pytest.raises(sqlite3.OperationalError, match="readonly"):
        conn.execute("DELETE FROM orders")
    conn.close()


def test_run_rejects_writes(db):
    with pytest.raises(UnsafeSQLError):
        db.run("DELETE FROM orders")


# ------------------------------------------------------------------ agent
def test_agent_happy_path(db):
    llm = ScriptedToolModel(
        responses=[
            tool_call("describe_table", table="orders"),
            tool_call("run_sql", query="SELECT COUNT(*) AS n FROM orders"),
            AIMessage(content="There are 600 orders."),
        ]
    )
    result = SQLAgent(llm, db).run("How many orders are there?")
    assert result.answer == "There are 600 orders."
    assert result.rows == [[600]] and result.columns == ["n"]
    assert [s.tool for s in result.steps] == ["describe_table", "run_sql"]
    assert result.corrections == 0


def test_agent_self_corrects_after_sql_error(db):
    llm = ScriptedToolModel(
        responses=[
            tool_call("run_sql", query="SELECT SUM(total) FROM orders"),  # no such column
            tool_call("run_sql", query="SELECT SUM(quantity * unit_price_inr) AS revenue FROM order_items"),
            AIMessage(content="Total revenue is shown above."),
        ]
    )
    result = SQLAgent(llm, db).run("Total revenue?")
    assert result.corrections == 1
    assert not result.steps[0].ok and "no such column" in result.steps[0].output
    assert result.steps[1].ok and result.columns == ["revenue"]


def test_agent_blocks_destructive_sql_and_reports_error(db):
    llm = ScriptedToolModel(
        responses=[tool_call("run_sql", query="DROP TABLE orders"), AIMessage(content="I cannot do that.")]
    )
    result = SQLAgent(llm, db).run("Delete all orders")
    assert "UnsafeSQLError" in result.steps[0].output
    assert result.sql is None
    assert "orders" in db.tables()


def test_agent_stops_at_step_limit(db):
    llm = ScriptedToolModel(responses=[tool_call("list_tables") for _ in range(5)])
    result = SQLAgent(llm, db, max_steps=3).run("loop forever")
    assert len(result.steps) == 3 and "step limit" in result.answer


# ------------------------------------------------------------------ API
@pytest.fixture
def client(db):
    app.state.db = db
    app.state.llm = ScriptedToolModel(
        responses=[
            tool_call("run_sql", query="SELECT city, COUNT(*) AS customers FROM customers GROUP BY city ORDER BY customers DESC LIMIT 1"),
            AIMessage(content="The city with the most customers is shown."),
        ]
    )
    with TestClient(app) as c:
        yield c
    del app.state.db, app.state.llm


def test_api_query(client):
    body = client.post("/query", json={"question": "Which city has the most customers?"}).json()
    assert body["columns"] == ["city", "customers"] and len(body["rows"]) == 1
    assert "latency_ms" in body


def test_api_schema(client):
    assert set(client.get("/schema").json()) == {"customers", "order_items", "orders", "products"}


def test_api_sql_endpoint_guards(client):
    assert client.post("/sql", json={"sql": "DROP TABLE orders"}).status_code == 400
    assert client.post("/sql", json={"sql": "SELECT nope FROM orders"}).status_code == 422
    assert client.post("/sql", json={"sql": "SELECT COUNT(*) FROM products"}).json()["rows"] == [[16]]
