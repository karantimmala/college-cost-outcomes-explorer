from __future__ import annotations

import argparse
import json
import statistics
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from college_explorer.db import mysql_connection


INDEXES = {
    "year_band_price": "CREATE INDEX idx_price_year_band_price ON net_prices (data_year, income_band, net_price)",
    "band_year_price": "CREATE INDEX idx_q1_band_year_price ON net_prices (income_band, data_year, net_price, unitid)",
    "year_price_band": "CREATE INDEX idx_q1_year_price_band ON net_prices (data_year, net_price, income_band, unitid)",
}
INDEX_NAMES = {
    "year_band_price": "idx_price_year_band_price",
    "band_year_price": "idx_q1_band_year_price",
    "year_price_band": "idx_q1_year_price_band",
}

QUERY = """
SELECT i.institution_name, np.net_price, iy.completion_rate
FROM institutions i
JOIN institution_years iy ON iy.unitid = i.unitid
JOIN net_prices np ON np.unitid = iy.unitid AND np.data_year = iy.data_year
WHERE i.state = %s
  AND iy.data_year = %s
  AND iy.control_name = %s
  AND np.income_band = %s
  AND np.net_price <= %s
ORDER BY np.net_price, iy.completion_rate DESC
LIMIT 25
"""


def existing_indexes(cursor) -> set[str]:
    cursor.execute("SHOW INDEX FROM net_prices")
    return {row[2] for row in cursor.fetchall()}


def drop_experiment_indexes(cursor) -> None:
    existing = existing_indexes(cursor)
    for index_name in INDEX_NAMES.values():
        if index_name in existing:
            cursor.execute(f"DROP INDEX {index_name} ON net_prices")


def install_design(cursor, design: str) -> None:
    drop_experiment_indexes(cursor)
    if design != "no_additional_index":
        cursor.execute(INDEXES[design])


def explain(cursor, params: tuple[Any, ...]) -> str:
    cursor.execute("EXPLAIN ANALYZE " + QUERY, params)
    return "\n".join(str(row[0]) for row in cursor.fetchall())


def measured_runs(cursor, params: tuple[Any, ...], repetitions: int) -> tuple[list[float], int]:
    cursor.execute(QUERY, params)
    cursor.fetchall()  # warm-up, not measured
    timings_ms: list[float] = []
    row_count = 0
    for _ in range(repetitions):
        start = time.perf_counter_ns()
        cursor.execute(QUERY, params)
        rows = cursor.fetchall()
        elapsed_ms = (time.perf_counter_ns() - start) / 1_000_000
        timings_ms.append(round(elapsed_ms, 4))
        row_count = len(rows)
    return timings_ms, row_count


def main() -> None:
    parser = argparse.ArgumentParser(description="Controlled Q1 physical-design experiment")
    parser.add_argument("--state", default="CA")
    parser.add_argument("--year", type=int, default=2024)
    parser.add_argument("--control", default="Public")
    parser.add_argument("--income-band", default="$0-$30,000")
    parser.add_argument("--budgets", nargs="+", type=int, default=[10000, 60000])
    parser.add_argument("--repetitions", type=int, default=7)
    parser.add_argument("--output", default="experiments/results/q1_results.json")
    args = parser.parse_args()
    if args.repetitions < 7:
        raise SystemExit("Use at least seven repetitions to match the proposal evidence plan.")

    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    evidence: dict[str, Any] = {
        "recorded_at_utc": datetime.now(timezone.utc).isoformat(),
        "query": QUERY.strip(),
        "fixed_predicates": {
            "state": args.state,
            "year": args.year,
            "control": args.control,
            "income_band": args.income_band,
        },
        "repetitions": args.repetitions,
        "tests": [],
    }

    with mysql_connection() as connection:
        cursor = connection.cursor()
        try:
            cursor.execute("SELECT 'institutions', COUNT(*) FROM institutions UNION ALL "
                           "SELECT 'institution_years', COUNT(*) FROM institution_years UNION ALL "
                           "SELECT 'net_prices', COUNT(*) FROM net_prices")
            evidence["table_sizes"] = {name: count for name, count in cursor.fetchall()}

            for design in ("no_additional_index", "year_band_price", "band_year_price", "year_price_band"):
                install_design(cursor, design)
                connection.commit()
                for budget in args.budgets:
                    params = (args.state, args.year, args.control, args.income_band, budget)
                    plan = explain(cursor, params)
                    timings, row_count = measured_runs(cursor, params, args.repetitions)
                    evidence["tests"].append(
                        {
                            "design": design,
                            "index_definition": INDEXES.get(design),
                            "budget": budget,
                            "returned_rows": row_count,
                            "timings_ms": timings,
                            "median_ms": round(statistics.median(timings), 4),
                            "min_ms": min(timings),
                            "max_ms": max(timings),
                            "explain_analyze": plan,
                        }
                    )
                    print(f"{design:22s} budget={budget:6d} median={statistics.median(timings):.4f} ms rows={row_count}")
        finally:
            # Leave the application in its recommended default physical design.
            drop_experiment_indexes(cursor)
            cursor.execute(INDEXES["year_band_price"])
            connection.commit()
            cursor.close()

    output.write_text(json.dumps(evidence, indent=2), encoding="utf-8")
    print(f"Saved plans and repeated timings to {output}")


if __name__ == "__main__":
    main()

