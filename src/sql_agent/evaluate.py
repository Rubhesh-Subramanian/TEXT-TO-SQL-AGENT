"""Execution accuracy: does the agent's query return the same result set as the gold query?

    python -m sql_agent.evaluate --db data/demo.db
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .agent import ask, build_agent
from .db import build_demo_db, run_query
from .llm import get_llm


def normalise(rows: list[tuple]) -> list[tuple]:
    """Order-insensitive comparison with rounded floats."""
    return sorted(tuple(round(v, 1) if isinstance(v, float) else v for v in r) for r in rows)


def same_result(db: Path, predicted_sql: str | None, gold_sql: str) -> bool:
    if not predicted_sql:
        return False
    try:
        _, got = run_query(db, predicted_sql)
    except Exception:  # noqa: BLE001
        return False
    _, want = run_query(db, gold_sql)
    return normalise(got) == normalise(want)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--db", type=Path, default=Path("data/demo.db"))
    p.add_argument("--questions", type=Path, default=Path("data/eval_questions.jsonl"))
    args = p.parse_args()
    if not args.db.exists():
        args.db.parent.mkdir(parents=True, exist_ok=True)
        build_demo_db(args.db)

    agent = build_agent(args.db, get_llm())
    items = [json.loads(line) for line in args.questions.read_text().splitlines() if line.strip()]
    correct, retries = 0, 0
    for item in items:
        state = ask(agent, item["question"])
        ok = same_result(args.db, state.get("safe_sql"), item["gold_sql"])
        correct += ok
        retries += state["attempts"] - 1
        print(f"{'PASS' if ok else 'FAIL'}  [{item['difficulty']}] {item['question']}")
    print(f"\nExecution accuracy: {correct}/{len(items)} = {correct / len(items):.0%}; self-corrections: {retries}")


if __name__ == "__main__":
    main()
