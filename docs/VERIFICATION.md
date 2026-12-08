# Verification Record

Verification performed on the delivered source:

- Python syntax compilation passed for the application, database layer, ETL, experiment runner, and tests.
- Both transformation unit tests passed.
- The pinned Python package versions resolved successfully from PyPI.
- `docker-compose.yml` parsed successfully and contains the four expected services.
- The official JSON snapshot parsed successfully and contains 50 institution profiles.
- Transformation of the snapshot produced 50 institutions, 400 institution-year rows, 2,000 net-price rows, 4,334 offerings, 4,334 de-duplicated program-outcome keys, and zero rejected source records.
- The snapshot contains 25 California and 25 Texas four-year institutions covering public, private nonprofit, and private for-profit control types.

Docker itself was not installed in the build environment, so the live MySQL/MongoDB/Streamlit container integration must be executed on the presentation computer. The exact first-run and validation commands are:

```powershell
docker compose up --build
docker compose exec app python -m etl.validate
docker compose exec app python -m experiments.run_q1_experiment
```

Do this before presentation day, retain the real `EXPLAIN ANALYZE` outputs, and use only measured results in the demo.

