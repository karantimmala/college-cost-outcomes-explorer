# Phase II Database Demo Cheat Sheet

## Core message

This is a database system, not a UI project. College Scorecard data is acquired reproducibly, transformed into correct relational grains, loaded transactionally into MySQL, queried with six meaningful workloads, analyzed under alternative B+ tree indexes using `EXPLAIN ANALYZE`, and compared with a bounded embedded MongoDB representation.

## Architecture

`Scorecard API -> raw JSON + hash -> Python ETL -> MySQL + MongoDB -> parameterized queries -> Streamlit`

## Most important design decision

- UNITID = institution branch.
- OPEID6 = reporting group containing one or more branches.
- Offerings/annual data use UNITID.
- Program debt/earnings use OPEID6.
- Never sum the same OPEID6 outcome once per branch.

## Main grains

- `institutions`: UNITID.
- `institution_years`: UNITID + year.
- `net_prices`: UNITID + year + income band.
- `fields_of_study`: CIP4 + credential.
- `institution_offerings`: UNITID + CIP4 + credential.
- `program_outcomes`: OPEID6 + CIP4 + credential + cohort.

## Integrity

- Composite PKs enforce natural uniqueness.
- FKs prevent orphans.
- CHECK constraints enforce valid rates/nonnegative amounts.
- DECIMAL stores money/rates.
- Missing/suppressed values remain NULL, never zero.
- Transaction commits all relational rows or rolls back all.
- Source hash + upserts make loading reproducible/idempotent.

## Queries to demonstrate

- Q1 affordability: joins + equality/range + ORDER BY + LIMIT.
- Q3 history: `(unitid,year)` access + LEFT JOIN + chronological order.
- Q4 programs: field-led joins across UNITID/OPEID6 + missing outcomes.
- Q5 data quality: GROUP BY + conditional aggregation.

## Physical experiment

Compare:

1. No price search index.
2. `(data_year,income_band,net_price)`.
3. `(income_band,data_year,net_price,unitid)`.
4. `(data_year,net_price,income_band,unitid)`.

Use $10k versus $60k budgets, warm-up, seven runs, median, and full plans.

Explain B+ tree, leftmost prefix, equality before range, selectivity, rows/loops, join order, and sorting. Do not claim an algorithm or winner without plan evidence.

## MongoDB

One embedded college profile is easy to retrieve without joins. MySQL provides stronger cross-table integrity and avoids duplicating shared outcomes. MongoDB is a modest comparison, not a complete second system.

## Essential commands

```powershell
docker compose up -d
docker compose exec app python -m etl.validate
docker compose exec app python -m experiments.run_q1_experiment
docker compose exec mysql mysql -ucollege_app -pcollege_app_password college_explorer
```

## Never say

- Missing means zero.
- Higher earnings were caused by the college.
- MySQL used a join algorithm without showing the plan.
- An index always improves a query.
- The UI is the main project contribution.

## Honest limitations

- 50 institutions rather than proposed 200-500 profiles.
- Small relations may produce close timing results.
- API null combines some unavailable/suppressed reasons.
- Results are aggregate associations, not individual predictions or causal effects.

