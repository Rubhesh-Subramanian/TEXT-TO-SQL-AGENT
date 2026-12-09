"""Database schema, demo data and read-only access.

Schema (one row per local authority per year):
  areas(code TEXT PK, name TEXT, region TEXT)
  population(area_code TEXT, year INT, population INT)
  earnings(area_code TEXT, year INT, median_weekly_pay REAL)

`build_demo_db` creates SYNTHETIC numbers for tests and demos.
Use scripts/load_nomis.py to load real ONS data (population estimates, ASHE earnings) from Nomis.
"""

from __future__ import annotations

import random
import sqlite3
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE areas (code TEXT PRIMARY KEY, name TEXT NOT NULL, region TEXT NOT NULL);
CREATE TABLE population (area_code TEXT NOT NULL REFERENCES areas(code), year INTEGER NOT NULL,
                         population INTEGER NOT NULL, PRIMARY KEY (area_code, year));
CREATE TABLE earnings (area_code TEXT NOT NULL REFERENCES areas(code), year INTEGER NOT NULL,
                       median_weekly_pay REAL, PRIMARY KEY (area_code, year));
"""

DEMO_AREAS = [
    ("E06000018", "Nottingham", "East Midlands"),
    ("E07000170", "Ashfield", "East Midlands"),
    ("E06000016", "Leicester", "East Midlands"),
    ("E08000035", "Leeds", "Yorkshire and The Humber"),
    ("E08000019", "Sheffield", "Yorkshire and The Humber"),
    ("E08000003", "Manchester", "North West"),
    ("E08000012", "Liverpool", "North West"),
    ("E09000033", "Westminster", "London"),
    ("E09000030", "Tower Hamlets", "London"),
    ("E06000023", "Bristol, City of", "South West"),
]


def build_demo_db(path: Path, seed: int = 42) -> Path:
    """Synthetic values with realistic shape. Not real ONS figures."""
    rng = random.Random(seed)
    path.unlink(missing_ok=True)
    con = sqlite3.connect(path)
    con.executescript(SCHEMA)
    con.executemany("INSERT INTO areas VALUES (?, ?, ?)", DEMO_AREAS)
    for code, _, region in DEMO_AREAS:
        pop = rng.randint(120_000, 800_000)
        pay = rng.uniform(520, 640) + (180 if region == "London" else 0)
        for year in range(2019, 2025):
            pop = int(pop * rng.uniform(1.002, 1.012))
            pay = pay * rng.uniform(1.02, 1.06)
            con.execute("INSERT INTO population VALUES (?, ?, ?)", (code, year, pop))
            con.execute("INSERT INTO earnings VALUES (?, ?, ?)", (code, year, round(pay, 1)))
    con.commit()
    con.close()
    return path


def schema_description(path: Path) -> str:
    con = connect_readonly(path)
    rows = con.execute("SELECT sql FROM sqlite_master WHERE type='table' ORDER BY name").fetchall()
    regions = [r[0] for r in con.execute("SELECT DISTINCT region FROM areas ORDER BY region")]
    years = con.execute("SELECT MIN(year), MAX(year) FROM population").fetchone()
    con.close()
    return ("\n".join(r[0] for r in rows) + f"\n-- regions: {', '.join(regions)}"
            + f"\n-- years available: {years[0]}-{years[1]}")


def table_names(path: Path) -> set[str]:
    con = connect_readonly(path)
    names = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    con.close()
    return names


def connect_readonly(path: Path) -> sqlite3.Connection:
    # mode=ro: even if a write slipped past the guardrails, SQLite would refuse it
    return sqlite3.connect(f"file:{path}?mode=ro", uri=True)


def run_query(path: Path, sql: str, timeout_s: float = 3.0, max_rows: int = 200) -> tuple[list[str], list[tuple]]:
    con = connect_readonly(path)
    deadline = time.monotonic() + timeout_s
    # Abort runaway queries: SQLite calls this every N VM steps; non-zero return cancels
    con.set_progress_handler(lambda: int(time.monotonic() > deadline), 10_000)
    try:
        cur = con.execute(sql)
        cols = [d[0] for d in cur.description or []]
        return cols, cur.fetchmany(max_rows)
    finally:
        con.close()
