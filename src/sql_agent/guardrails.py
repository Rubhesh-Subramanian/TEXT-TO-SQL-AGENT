"""Validate model-written SQL before it touches the database."""

from __future__ import annotations

import sqlglot
from sqlglot import exp


class UnsafeSQL(ValueError):
    pass


FORBIDDEN = (exp.Insert, exp.Update, exp.Delete, exp.Drop, exp.Create, exp.Alter, exp.Command,
             exp.Pragma, exp.Attach, exp.Detach)


def validate(sql: str, allowed_tables: set[str], row_limit: int = 200) -> str:
    """Return a safe, LIMITed version of the query or raise UnsafeSQL.

    Rules: exactly one statement; read-only SELECT (CTEs allowed); only known tables;
    a LIMIT is added if missing.
    """
    try:
        statements = [s for s in sqlglot.parse(sql, read="sqlite") if s is not None]
    except sqlglot.errors.ParseError as e:
        raise UnsafeSQL(f"SQL does not parse: {e}") from e
    if len(statements) != 1:
        raise UnsafeSQL("Exactly one SQL statement is allowed")
    tree = statements[0]
    if not isinstance(tree, (exp.Select, exp.Union, exp.Intersect, exp.Except)):
        raise UnsafeSQL(f"Only SELECT queries are allowed, got {tree.key.upper()}")
    for node in tree.walk():
        if isinstance(node, FORBIDDEN):
            raise UnsafeSQL(f"Forbidden operation: {node.key.upper()}")

    cte_names = {cte.alias_or_name for cte in tree.find_all(exp.CTE)}
    used = {t.name for t in tree.find_all(exp.Table)} - cte_names
    unknown = used - allowed_tables
    if unknown:
        raise UnsafeSQL(f"Unknown or disallowed tables: {', '.join(sorted(unknown))}")

    if isinstance(tree, exp.Select) and tree.args.get("limit") is None:
        tree = tree.limit(row_limit)
    return tree.sql(dialect="sqlite")
