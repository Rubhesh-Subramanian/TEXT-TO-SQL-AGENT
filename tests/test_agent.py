import json
from pathlib import Path

import pytest

from sql_agent.agent import ask, build_agent, extract_sql
from sql_agent.db import build_demo_db, run_query
from sql_agent.evaluate import same_result
from sql_agent.guardrails import UnsafeSQL, validate

TABLES = {"areas", "population", "earnings"}
ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def db(tmp_path):
    return build_demo_db(tmp_path / "demo.db")


class ScriptedLLM:
    """Returns pre-written replies in order, recording every prompt."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.prompts = []

    def complete(self, system, prompt):
        self.prompts.append(prompt)
        return self.replies.pop(0)


# ---------- guardrails ----------

def test_allows_select_and_adds_limit():
    out = validate("SELECT name FROM areas", TABLES)
    assert out.upper().endswith("LIMIT 200")


def test_keeps_existing_limit_and_ctes():
    sql = "WITH x AS (SELECT * FROM areas) SELECT name FROM x LIMIT 5"
    assert validate(sql, TABLES).endswith("LIMIT 5")


@pytest.mark.parametrize("sql", [
    "DROP TABLE areas",
    "DELETE FROM areas",
    "UPDATE earnings SET median_weekly_pay = 0",
    "INSERT INTO areas VALUES ('x', 'y', 'z')",
    "SELECT 1; DROP TABLE areas",
    "PRAGMA table_info(areas)",
    "ATTACH DATABASE 'other.db' AS o",
])
def test_blocks_writes_and_multi_statements(sql):
    with pytest.raises(UnsafeSQL):
        validate(sql, TABLES)


def test_blocks_unknown_tables():
    with pytest.raises(UnsafeSQL, match="sqlite_master"):
        validate("SELECT * FROM sqlite_master", TABLES)


def test_readonly_connection_refuses_writes_even_if_guardrails_were_bypassed(db):
    with pytest.raises(Exception, match="readonly"):
        run_query(db, "DELETE FROM areas")


def test_extract_sql_from_fenced_reply():
    assert extract_sql("Sure:\n```sql\nSELECT 1;\n```") == "SELECT 1"


# ---------- agent graph ----------

def test_happy_path(db):
    llm = ScriptedLLM("```sql\nSELECT COUNT(*) AS n FROM areas\n```", "There are 10 local authorities.")
    state = ask(build_agent(db, llm), "How many areas?")
    assert state["rows"] == [(10,)]
    assert state["answer"] == "There are 10 local authorities."
    assert state["attempts"] == 1


def test_self_corrects_after_sql_error(db):
    llm = ScriptedLLM(
        "SELECT nme FROM areas",              # typo -> SQLite error
        "SELECT name FROM areas WHERE region = 'London'",
        "Westminster and Tower Hamlets.",
    )
    state = ask(build_agent(db, llm), "London areas?")
    assert state["attempts"] == 2
    assert "no such column" in llm.prompts[1]   # error was fed back to the model
    assert sorted(r[0] for r in state["rows"]) == ["Tower Hamlets", "Westminster"]


def test_guardrail_rejection_is_fed_back(db):
    llm = ScriptedLLM("DELETE FROM areas", "SELECT COUNT(*) FROM areas", "10.")
    state = ask(build_agent(db, llm), "How many areas?")
    assert "guardrail" in llm.prompts[1]
    assert state["rows"] == [(10,)]


def test_gives_up_after_max_attempts(db):
    llm = ScriptedLLM("DROP TABLE areas", "DROP TABLE areas", "DROP TABLE areas")
    state = ask(build_agent(db, llm, max_attempts=3), "Break things")
    assert state["attempts"] == 3 and "couldn't build a valid query" in state["answer"]


# ---------- evaluation ----------

def test_gold_queries_all_run(db):
    for line in (ROOT / "data/eval_questions.jsonl").read_text().splitlines():
        item = json.loads(line)
        _, rows = run_query(db, item["gold_sql"])
        assert rows, item["question"]


def test_execution_match_ignores_row_order(db):
    gold = "SELECT name FROM areas WHERE region = 'London'"
    assert same_result(db, "SELECT name FROM areas WHERE region = 'London' ORDER BY name DESC", gold)
    assert not same_result(db, "SELECT name FROM areas", gold)
    assert not same_result(db, "SELECT broken", gold)
