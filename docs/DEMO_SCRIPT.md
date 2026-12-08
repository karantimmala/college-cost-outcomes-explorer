# Phase II Demo Script

Target length: 12-15 minutes. This is a working-system demonstration; slides are optional supporting material.

## Before class

1. Start Docker Desktop.
2. In the project root run `docker compose up --build`.
3. In a second PowerShell run `docker compose exec app python -m etl.validate`.
4. Open <http://localhost:8501> and test all four tabs.
5. Open the MySQL command prompt and pre-type the `SHOW TABLES` and `EXPLAIN ANALYZE` commands.
6. Keep screenshots/text copies of query plans as a backup, but demonstrate live if possible.
7. Do not download API data during the live demo; use the reproducible loaded snapshot.

## 0:00-1:00 - Problem and scope

Say:

> Prospective students must compare family-income-based net price, completion, program, debt, and earnings measures that have different grains and missing values. We built a database-backed explorer using College Scorecard data. MySQL is the primary normalized system; Streamlit provides a simple interface; MongoDB demonstrates a bounded embedded alternative.

State the limitation: aggregate published measures are not personal predictions and do not imply causation.

## 1:00-3:00 - Acquisition and ETL

Show `etl/download_scorecard_api.py`, `etl/transform.py`, and the Data Quality tab.

Explain:

- eight annual institution years plus latest field-of-study programs;
- UNITID branch grain versus OPEID6 group grain;
- nulls remain null and never become zero;
- source URL, release, SHA-256, timestamps, accepted/rejected rows are stored in `import_batches`;
- parent tables load before child tables in one MySQL transaction.

Run or show `python -m etl.validate` and point out zero orphan/invalid checks.

## 3:00-5:00 - Schema

Show the ER model in `docs/BEGINNER_GUIDE.md` or the proposal diagram.

Explain these three relationships clearly:

1. `institutions` to `institution_years` is one-to-many by UNITID.
2. `institution_years` to `net_prices` is one-to-many by income band.
3. `program_groups` to `program_outcomes` uses OPEID6, while branch availability uses UNITID through `institution_offerings`.

In MySQL run:

```sql
SHOW TABLES;
SELECT COUNT(*) FROM institutions;
SELECT COUNT(*) FROM institution_years;
SELECT COUNT(*) FROM net_prices;
SELECT COUNT(*) FROM institution_offerings;
```

## 5:00-8:00 - Query workload through the UI

### Find colleges

Run Q1 with a state/year/control/income band/budget that you tested before class. Explain selection, three-table join, range predicate, sorting, and LIMIT.

Run Q6 with a completion threshold. Explain why this is a different decision question, not an artificial checklist query.

### Compare colleges

Select two or three colleges. Show Q2 bands and Q3 historical trend. Point out that Q3 uses a LEFT JOIN so an institution-year remains visible even if that price is missing.

### Explore programs

Search `Computer` or CIP4 `1101`, optionally Bachelor's Degree. Explain the five-table join and why `DISTINCT` plus OPEID6-grain outcomes prevents accidental summing across branches.

### Data quality

Show Q5 missingness percentages and the import batch.

## 8:00-12:00 - Physical design and query processing

Open `sql/experiments/q1_index_alternatives.sql`.

State the application question before the plan:

> For a chosen peer group and income band, which colleges are below a budget, ordered by price and completion?

Compare the saved/live plans for:

- baseline `(data_year, income_band, net_price)`;
- equality-first `(income_band, data_year, net_price, unitid)`;
- range-earlier `(data_year, net_price, income_band, unitid)`.

For each, identify actual time, rows examined, join order, and sort behavior. Report the median of at least seven comparable runs. Compare narrow and broad budgets to explain selectivity.

Use these exact concepts: B+ tree leftmost prefix, equality before range, predicate selectivity, nested-loop indexed lookup, explicit sort versus index ordering, and why MySQL may reject an available index.

Never invent a timing. Use only results measured on the final loaded database.

## 12:00-13:30 - NoSQL comparison

On the Data Quality tab expand one MongoDB document. Explain that a single document includes identity, annual metrics, price maps, and programs.

Compare:

- MySQL: less duplication, foreign keys, joins, safer shared-outcome updates.
- MongoDB: convenient whole-profile reads, flexible nested structure, but more duplication and application-managed integrity.

State that replicating the whole system in MongoDB is intentionally outside scope.

## 13:30-15:00 - Findings and questions

Summarize:

- correct data grain is as important as the UI;
- missing values affect rankings and coverage;
- composite-index order and selectivity influence access paths;
- the best representation depends on access/update patterns.

Both teammates should be ready to answer:

- Why use both UNITID and OPEID6?
- Why is net price a child table?
- Why not store missing values as zero?
- What does the composite primary key guarantee?
- What changed between the index experiments and why?
- Which plan did MySQL choose?
- Why is the MongoDB scope smaller?
- How do you know the load is reproducible?

