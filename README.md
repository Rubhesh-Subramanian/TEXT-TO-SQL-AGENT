# Text-to-SQL Agent

![CI](https://github.com/USERNAME/text-to-sql-agent/actions/workflows/ci.yml/badge.svg)

Ask questions about UK local-authority population and earnings in plain English. An LLM agent writes the SQL, a guardrail layer checks it, and the agent **fixes its own mistakes** when a query fails.

> *"Which East Midlands area had the lowest median weekly pay in 2024?"*
> → writes SQL → passes the guardrails → runs read-only → answers with the figure

**Stack:** Python · LangGraph · sqlglot · SQLite · Anthropic / OpenAI APIs · pytest · GitHub Actions
**Data:** ONS population estimates and ASHE earnings via [Nomis](https://www.nomisweb.co.uk). A synthetic demo database is included for tests.

## The agent graph
```
           ┌──────────── retry with error message ───────────┐
           ▼                                                  │
  generate_sql ──► check (guardrails) ──► execute (read-only) ┴──► answer
                         │                    │
                         └── after N failures ┴──► give_up (honest failure message)
```
Built as an explicit LangGraph `StateGraph`, so every step is visible, testable and recorded in a trace (`--show-sql`).

## Safety: three layers
Letting an LLM write SQL against a real database is risky, so the agent defends in depth:
1. **Static validation (sqlglot):** the query is parsed, not regex-matched. It must be exactly one `SELECT` (CTEs allowed), with no `INSERT`/`UPDATE`/`DELETE`/`DROP`/`PRAGMA`/`ATTACH`, and only whitelisted tables (no `sqlite_master`). A `LIMIT` is added if missing.
2. **Read-only connection:** SQLite is opened with `mode=ro`, so even a write that somehow slipped through would be refused. A test proves this.
3. **Timeout:** a progress handler cancels runaway queries after 3 seconds.

Rejections and SQL errors aren't dead ends. The error text goes back to the model, which gets up to 3 attempts in total.

## Run it
```bash
pip install -e ".[dev,anthropic]"
export LLM_PROVIDER=anthropic ANTHROPIC_API_KEY=...
python -m sql_agent.cli "Which area's population grew the most between 2019 and 2024?" --show-sql
```
The first run creates `data/demo.db` with **synthetic** figures. To use real ONS data, download the CSVs from Nomis and load them with `scripts/load_nomis.py`; the usage notes are at the top of that script.

## Evaluation: execution accuracy
`data/eval_questions.jsonl` has 10 questions (easy, medium and hard) with gold SQL. A prediction counts as correct if **its result set matches the gold query's result set**, ignoring row order. This is the standard text-to-SQL metric, and it accepts any correct SQL, not just one exact string.
```bash
python -m sql_agent.evaluate
```
This prints PASS/FAIL for each question, then overall execution accuracy and the number of self-corrections the agent needed. Record your model's score here after the first run.

## Tests
`pytest -q` (18 tests) uses a scripted fake LLM, so it runs with no API key. The tests cover:
- Every guardrail rule, including multi-statement injection
- The read-only connection refusing writes
- Self-correction after a SQL error and after a guardrail rejection, and giving up after N attempts
- The evaluation's order-insensitive comparison, and that every gold query runs

## What I'd do next
- Few-shot examples chosen by similarity to the question
- A clarifying-question node for ambiguous requests ("pay" could mean weekly or annual)
- Run against PostgreSQL with a read-only role, plus row-level security
