# College Cost and Student Outcomes Explorer

A complete Phase II database project for DSCI 551. It loads a real U.S. Department of Education College Scorecard snapshot into a normalized MySQL database, creates an embedded MongoDB comparison, and serves six meaningful queries through a four-tab Streamlit application.

The included sample contains 50 four-year institutions from California and Texas, eight reporting years (2017-2024), family-income net prices, completion/admissions/Pell measures, and the latest field-of-study programs. The downloader can expand the sample when you have your own free `api.data.gov` key.

## Run the complete project

You need only [Docker Desktop](https://www.docker.com/products/docker-desktop/) and a web browser.

1. Start Docker Desktop and wait until it says the engine is running.
2. Open PowerShell in this project folder.
3. Create your local environment file:

   ```powershell
   Copy-Item .env.example .env
   ```

4. Build and start MySQL, MongoDB, the loader, and Streamlit:

   ```powershell
   docker compose up --build
   ```

5. Wait for a line beginning with `Batch ... complete`, then open <http://localhost:8501>.

The first build usually takes several minutes because Docker downloads the database images and Python packages. Later starts are faster.

## What Docker starts

| Service | Purpose | Host address |
|---|---|---|
| `mysql` | Primary normalized relational database | Docker network: `mysql:3306` |
| `mongo` | Modest embedded-document comparison | Docker network: `mongo:27017` |
| `loader` | One-time, idempotent ETL job | exits after loading |
| `app` | Streamlit user interface | <http://localhost:8501> |

The application never queries the public API during a search. The official snapshot is loaded first, then every UI result is read from MySQL. This matches the course requirement that results come from the implemented database.

## Verify the databases

Open another PowerShell window in the project folder while the system is running.

```powershell
docker compose ps
docker compose exec app python -m etl.validate
```

Run the controlled Q1 index experiment (four physical designs, narrow and broad budgets, seven measured runs each):

```powershell
docker compose exec app python -m experiments.run_q1_experiment
```

The script saves full `EXPLAIN ANALYZE` plans and timing evidence under `experiments/results/`, then restores the recommended application index.

Open a MySQL prompt:

```powershell
docker compose exec mysql mysql -ucollege_app -pcollege_app_password college_explorer
```

Useful SQL inside that prompt:

```sql
SHOW TABLES;
SELECT COUNT(*) FROM institutions;
SELECT COUNT(*) FROM institution_years;
SELECT COUNT(*) FROM net_prices;
SELECT COUNT(*) FROM institution_offerings;
SELECT * FROM import_batches ORDER BY batch_id DESC;
```

Open a MongoDB prompt:

```powershell
docker compose exec mongo mongosh -u college_admin -p college_mongo_password --authenticationDatabase admin college_explorer
```

Useful MongoDB commands:

```javascript
db.college_profiles.countDocuments({})
db.college_profiles.findOne({}, {name: 1, state: 1, annual_metrics: {$slice: -1}, programs: {$slice: 3}})
```

## Refresh from the official API

The bundled sample is enough for the demo. To download a fresh or larger snapshot, create a free key at <https://api.data.gov/signup/> and put it in `.env`:

```text
SCORECARD_API_KEY=your_real_key_here
```

Then run the downloader inside the app container. The following collects two pages of 50 four-year colleges from each state:

```powershell
docker compose run --rm app python -m etl.download_scorecard_api --states CA TX --pages-per-state 2 --per-page 50
docker compose run --rm loader
docker compose restart app
```

`DEMO_KEY` is intentionally rate-limited and is suitable only for a very small test. Keep the downloaded JSON in `data/raw/` so the exact snapshot is reproducible.

## Reset everything

Normal stop (data remains):

```powershell
docker compose down
```

Full reset (deletes only this project's Docker database volumes, then reloads from the bundled snapshot):

```powershell
docker compose down --volumes
docker compose up --build
```

## Project map

```text
app.py                         four-tab Streamlit UI
college_explorer/db.py         MySQL pool and MongoDB client
college_explorer/queries.py    Q1-Q6 parameterized SQL
etl/download_scorecard_api.py  official data acquisition
etl/transform.py               cleaning and normalization
etl/load_all.py                transactional MySQL + MongoDB load
etl/validate.py                row-count, orphan, range, and amount checks
sql/00_schema.sql              keys, constraints, and baseline indexes
sql/01_views.sql               reusable analytical views
sql/experiments/               EXPLAIN ANALYZE experiments
experiments/run_q1_experiment.py automated seven-run Q1 comparison
data/raw/scorecard_sample.json reproducible official snapshot
docs/BEGINNER_GUIDE.md         detailed architecture and execution tutorial
docs/DEMO_SCRIPT.md            Phase II speaking and click-by-click script
docs/PHASE2_CHECKLIST.md       rubric-aligned completion checklist
docs/VERIFICATION.md           completed checks and final-machine checks
docs/DATA_SOURCES.md           official links and exact source-to-table mapping
docs/BACKEND_DATABASE_DEMO_GUIDE.md database concepts, architecture, plans, and demo answers
docs/PHASE2_DEMO_CHEAT_SHEET.md one-page rehearsal and presentation reference
```

## Important interpretation limits

- Reported net price is an aggregate measure for a family-income band, not a personal financial-aid quote.
- Program earnings and debt describe published cohorts and must not be interpreted as causal predictions.
- The API returns both unavailable and privacy-suppressed values as `null`; this sample labels them `UNAVAILABLE_OR_SUPPRESSED` and never converts them to zero.
- Negative source net-price anomalies remain in the raw JSON but are loaded as SQL `NULL` with `NEGATIVE_SOURCE_VALUE_REJECTED`, preserving the nonnegative database constraint without silently turning them into zero.
- OPEID6 group outcomes can be repeated across UNITID branches in the source. The relational design stores each group outcome once and does not sum it across branches.

For a first-time learner, continue with [docs/BEGINNER_GUIDE.md](docs/BEGINNER_GUIDE.md). For presentation day, use [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md).

