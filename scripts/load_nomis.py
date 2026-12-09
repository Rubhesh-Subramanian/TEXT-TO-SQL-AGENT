"""Load real ONS statistics, downloaded as CSV from Nomis (https://www.nomisweb.co.uk), into the agent's schema.

Suggested downloads, at local authority district level:
  * Population estimates - local authority based by single year of age (total, all ages)
  * Annual Survey of Hours and Earnings - resident analysis (median gross weekly pay, full-time workers)

Each CSV needs an area code column, an area name column, a year column and a value column.
Column names differ between Nomis exports, so pass them explicitly:

    python scripts/load_nomis.py data/ons.db \
        --population pop.csv --earnings ashe.csv \
        --code-col GEOGRAPHY_CODE --name-col GEOGRAPHY_NAME --year-col DATE --value-col OBS_VALUE \
        --regions regions.csv     # optional: code,region lookup (ONS LAD-to-region file)
"""

import argparse
import csv
import sqlite3
from pathlib import Path

from sql_agent.db import SCHEMA


def read(path: Path, a: argparse.Namespace) -> list[tuple[str, str, int, float]]:
    out = []
    with path.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            value = row[a.value_col].strip()
            if not value or not value.replace(".", "", 1).isdigit():
                continue  # Nomis marks suppressed or unreliable estimates with symbols
            out.append((row[a.code_col], row[a.name_col], int(str(row[a.year_col])[:4]), float(value)))
    return out


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("db", type=Path)
    p.add_argument("--population", type=Path, required=True)
    p.add_argument("--earnings", type=Path, required=True)
    p.add_argument("--regions", type=Path)
    p.add_argument("--code-col", default="GEOGRAPHY_CODE")
    p.add_argument("--name-col", default="GEOGRAPHY_NAME")
    p.add_argument("--year-col", default="DATE")
    p.add_argument("--value-col", default="OBS_VALUE")
    a = p.parse_args()

    regions = {}
    if a.regions:
        with a.regions.open(encoding="utf-8-sig", newline="") as f:
            regions = {r["code"]: r["region"] for r in csv.DictReader(f)}

    pop, pay = read(a.population, a), read(a.earnings, a)
    a.db.unlink(missing_ok=True)
    con = sqlite3.connect(a.db)
    con.executescript(SCHEMA)
    areas = {(code, name) for code, name, _, _ in pop + pay}
    con.executemany("INSERT OR IGNORE INTO areas VALUES (?, ?, ?)",
                    [(c, n, regions.get(c, "Unknown")) for c, n in areas])
    con.executemany("INSERT OR REPLACE INTO population VALUES (?, ?, ?)", [(c, y, int(v)) for c, _, y, v in pop])
    con.executemany("INSERT OR REPLACE INTO earnings VALUES (?, ?, ?)", [(c, y, v) for c, _, y, v in pay])
    con.commit()
    print(f"Loaded {len(areas)} areas, {len(pop)} population rows, {len(pay)} earnings rows into {a.db}")


if __name__ == "__main__":
    main()
