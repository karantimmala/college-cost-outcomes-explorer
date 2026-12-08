# Phase II Completion Checklist

## Required by the course demo

- [x] Working database system, not only slides.
- [x] Reproducible acquisition script and bundled official snapshot.
- [x] Cleaning/transformation with null, identifier, data type, and grain handling.
- [x] Implemented MySQL schema with primary keys, foreign keys, checks, and indexes.
- [x] Representative real data and import provenance.
- [x] Six meaningful queries covering filters, joins, aggregation, GROUP BY, ORDER BY, ranges, and missingness.
- [x] Four-tab Streamlit application that reads live database results.
- [x] Physical-design experiment scripts using `EXPLAIN ANALYZE`.
- [x] F1 comparison of multiple composite-index orders and selectivities.
- [x] F2 program join experiment and F3 history versus broad aggregation experiment.
- [x] MongoDB embedded-profile subset and comparable operations.
- [x] Validation for orphan rows, rate ranges, negative amounts, and import status.
- [x] Beginner execution guide and demo script.

## Must be completed on your final demo machine

- [ ] Install/start Docker Desktop.
- [ ] Run `docker compose up --build` from a clean volume.
- [ ] Run `docker compose exec app python -m etl.validate` and save the output.
- [ ] Record final table row counts and approximate database size.
- [ ] Execute each of Q1-Q6 using predicate values that return useful rows.
- [ ] Run every physical design condition on the same loaded snapshot.
- [ ] Collect at least seven comparable timings per condition and calculate medians.
- [ ] Save full `EXPLAIN ANALYZE` output for each comparison.
- [ ] Annotate access paths, estimated/actual rows, loops, join order, sort, and temporary operations.
- [ ] Capture a natural case where an available index is rejected or has little benefit, if observed.
- [ ] Rehearse the live demonstration with both team members.
- [ ] Confirm both members can explain the whole pipeline, not only assigned portions.
- [ ] Keep an offline copy of the repository and plan evidence.

## Suggested evidence table

Fill this with real measurements; do not use placeholders in the final presentation.

| Experiment | Indexes present | Predicates | Median of 7+ runs | Actual rows | Sort/temp behavior | Interpretation |
|---|---|---|---:|---:|---|---|
| F1 baseline | | narrow budget | | | | |
| F1 equality-first | | narrow budget | | | | |
| F1 range-earlier | | narrow budget | | | | |
| F1 baseline | | broad budget | | | | |
| F1 equality-first | | broad budget | | | | |
| F2 field-led | | CIP/credential | | | | |
| F2 without field index | | same CIP/credential | | | | |
| F3 one UNITID | PK only | one college | | | | |
| F3 broad group | PK only | all colleges | | | | |

## Scope note

The bundled sample is deliberately small enough for a reliable classroom startup. Before claiming large-data performance findings, expand the official snapshot with a personal API key or the bulk Scorecard files, reload, and rerun the plans. The course values accurate reasoning and controlled comparisons more than a large record count by itself.

