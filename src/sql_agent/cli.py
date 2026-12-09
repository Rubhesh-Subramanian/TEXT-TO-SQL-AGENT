"""python -m sql_agent.cli "Which East Midlands area had the highest median pay in 2024?" """

from __future__ import annotations

import argparse
from pathlib import Path

from .agent import ask, build_agent
from .db import build_demo_db
from .llm import get_llm


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("question")
    p.add_argument("--db", type=Path, default=Path("data/demo.db"))
    p.add_argument("--show-sql", action="store_true")
    args = p.parse_args()
    if not args.db.exists():
        args.db.parent.mkdir(parents=True, exist_ok=True)
        build_demo_db(args.db)
        print(f"Created synthetic demo database at {args.db}")

    state = ask(build_agent(args.db, get_llm()), args.question)
    print(state["answer"])
    if args.show_sql:
        print("\n".join(["", "Trace:", *state["trace"]]))
        if state.get("safe_sql"):
            print(f"\nExecuted: {state['safe_sql']}")


if __name__ == "__main__":
    main()
