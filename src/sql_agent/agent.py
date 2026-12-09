"""The agent as an explicit LangGraph state machine.

    generate_sql -> check (guardrails) -> execute -> answer
          ^              |                  |
          +---- retry ---+------------------+   (validation or SQL errors are fed back, max N times)
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import TypedDict

from langgraph.graph import END, StateGraph

from .db import run_query, schema_description, table_names
from .guardrails import UnsafeSQL, validate
from .llm import LLM

SQL_SYSTEM = (
    "You write a single SQLite SELECT query to answer a question about UK local-authority statistics. "
    "Use only the tables and columns in the schema. Return only the SQL inside ```sql ``` fences."
)
ANSWER_SYSTEM = (
    "Answer the question in one or two sentences using only the query result. "
    "Include the key figures. If the result is empty, say no matching data was found."
)


class AgentState(TypedDict, total=False):
    question: str
    sql: str
    safe_sql: str
    error: str | None
    attempts: int
    columns: list[str]
    rows: list[tuple]
    answer: str
    trace: list[str]


def extract_sql(text: str) -> str:
    m = re.search(r"```(?:sql)?\s*(.*?)```", text, flags=re.DOTALL | re.IGNORECASE)
    return (m.group(1) if m else text).strip().rstrip(";")


def build_agent(db_path: Path, llm: LLM, max_attempts: int = 3):
    schema = schema_description(db_path)
    allowed = table_names(db_path)

    def generate_sql(state: AgentState) -> AgentState:
        prompt = f"Schema:\n{schema}\n\nQuestion: {state['question']}"
        if state.get("error"):
            prompt += f"\n\nYour previous query:\n{state['sql']}\nfailed with: {state['error']}\nFix it."
        sql = extract_sql(llm.complete(SQL_SYSTEM, prompt))
        attempts = state.get("attempts", 0) + 1
        return {"sql": sql, "attempts": attempts, "error": None,
                "trace": [*state.get("trace", []), f"attempt {attempts}: {sql}"]}

    def check(state: AgentState) -> AgentState:
        try:
            return {"safe_sql": validate(state["sql"], allowed)}
        except UnsafeSQL as e:
            return {"error": f"guardrail: {e}", "trace": [*state["trace"], f"rejected: {e}"]}

    def execute(state: AgentState) -> AgentState:
        try:
            cols, rows = run_query(db_path, state["safe_sql"])
            return {"columns": cols, "rows": rows}
        except Exception as e:  # noqa: BLE001 - any database error is fed back to the model
            return {"error": f"database: {e}", "trace": [*state["trace"], f"sql error: {e}"]}

    def answer(state: AgentState) -> AgentState:
        table = "\n".join([" | ".join(state["columns"]), *(" | ".join(map(str, r)) for r in state["rows"][:50])])
        text = llm.complete(ANSWER_SYSTEM, f"Question: {state['question']}\nSQL: {state['safe_sql']}\nResult:\n{table}")
        return {"answer": text}

    def give_up(state: AgentState) -> AgentState:
        return {"answer": f"I couldn't build a valid query after {state['attempts']} attempts. "
                          f"Last error: {state['error']}"}

    def route(state: AgentState) -> str:
        if not state.get("error"):
            return "ok"
        return "retry" if state["attempts"] < max_attempts else "give_up"

    g = StateGraph(AgentState)
    for name, fn in [("generate_sql", generate_sql), ("check", check), ("execute", execute),
                     ("answer", answer), ("give_up", give_up)]:
        g.add_node(name, fn)
    g.set_entry_point("generate_sql")
    g.add_edge("generate_sql", "check")
    g.add_conditional_edges("check", route, {"ok": "execute", "retry": "generate_sql", "give_up": "give_up"})
    g.add_conditional_edges("execute", route, {"ok": "answer", "retry": "generate_sql", "give_up": "give_up"})
    g.add_edge("answer", END)
    g.add_edge("give_up", END)
    return g.compile()


def ask(agent, question: str) -> AgentState:
    return agent.invoke({"question": question, "attempts": 0, "trace": []})
