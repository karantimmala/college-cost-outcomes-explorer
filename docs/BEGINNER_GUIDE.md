# Beginner Guide: From Raw Data to a Working UI

This guide explains what every layer does, how the databases connect, how the UI reaches the data, and exactly where to execute each command.

## 1. The complete data path

```text
College Scorecard API / bundled JSON
              |
              v
etl/transform.py (clean, type, normalize, preserve nulls)
              |
       +------+------+
       |             |
       v             v
     MySQL         MongoDB
  7 normalized     embedded
  core entities     profiles
       |
       v
college_explorer/queries.py (parameterized Q1-Q6)
       |
       v
app.py (Streamlit controls, tables, charts)
       |
       v
http://localhost:8501 in your browser
```

The browser does not connect directly to either database. The browser talks to Streamlit. Streamlit's Python process connects to MySQL and MongoDB using the Docker service names `mysql` and `mongo`.

## 2. What each technology means

### MySQL

MySQL is the primary database and the focus of the course analysis. It stores data in related tables. Primary keys make each row unique; foreign keys prevent orphan rows; indexes help the optimizer find rows without scanning the entire table.

### MongoDB

MongoDB stores JSON-like documents. One `college_profiles` document embeds a college's annual metrics, income-band prices, and programs. This makes a whole-profile read convenient, but repeats field names and provides less relational integrity than the normalized MySQL design.

### Streamlit

Streamlit converts Python code into a web application. A `selectbox` or slider in `app.py` becomes a browser control. When you click a button, Python receives the selected values, executes a parameterized SQL query, receives database rows, and renders a table/chart.

### Docker Compose

Containers are isolated processes with their dependencies already defined. Compose gives all containers a private network. Inside that network:

- Streamlit reaches MySQL at hostname `mysql`, port `3306` on Docker's private network.
- Streamlit reaches MongoDB at hostname `mongo`, port `27017` on Docker's private network.
- Your Windows browser reaches Streamlit at `localhost:8501` because Compose publishes that port.

## 3. Install prerequisites on Windows

1. Install Docker Desktop from <https://www.docker.com/products/docker-desktop/>.
2. During installation, allow the WSL 2 backend if prompted.
3. Restart Windows if Docker asks.
4. Start Docker Desktop.
5. Wait until the bottom-left status says Docker is running.

You do not need to install Python, MySQL, MongoDB, or Streamlit on Windows for the Docker workflow.

## 4. Know where to run commands

All PowerShell commands in this guide run from the project root: the folder containing `docker-compose.yml` and `app.py`.

In File Explorer, open the folder, click the address bar, type `powershell`, and press Enter. Confirm the correct folder:

```powershell
Get-ChildItem
```

You should see `app.py`, `docker-compose.yml`, `etl`, `sql`, and `docs`.

## 5. First start, step by step

Create a private settings file from the safe template:

```powershell
Copy-Item .env.example .env
```

Build and run everything:

```powershell
docker compose up --build
```

What happens in order:

1. Docker downloads the MySQL 8.4, MongoDB 7, and Python 3.12 images.
2. Docker builds one Python image with the packages in `requirements.txt`.
3. MySQL starts and automatically executes `sql/00_schema.sql` and `sql/01_views.sql` on a new volume.
4. MongoDB starts with its administrator credentials.
5. Health checks wait until both databases accept connections.
6. The `loader` reads `data/raw/scorecard_sample.json`.
7. The loader hashes the source, records an import batch, transforms the records, inserts parents before children inside a MySQL transaction, and upserts MongoDB documents.
8. After the loader exits successfully, Streamlit starts.
9. Open <http://localhost:8501>.

Do not close the PowerShell window during the demo. `Ctrl+C` stops the foreground Compose session.

## 6. How a UI click becomes a database query

Use Q1 as the example.

1. In the browser, choose state, year, control type, income band, and maximum budget.
2. Click **Run Q1 affordability search**.
3. `app.py` reads the control values.
4. `app.py` calls `cached_query(Q1_AFFORDABLE_COLLEGES, parameters)`.
5. The SQL text is defined in `college_explorer/queries.py`.
6. `college_explorer/db.py` gets a connection from a MySQL connection pool.
7. The MySQL connector sends the SQL and values separately. `%s` placeholders prevent the values from becoming executable SQL.
8. MySQL's optimizer selects access paths and join order, executes the query, and returns rows.
9. The connector converts rows into a Pandas DataFrame.
10. Streamlit sends the resulting table and Plotly chart to the browser.

This is the key connection code in plain language:

```python
cursor.execute(sql, parameters)  # SQL and user values are separate
rows = cursor.fetchall()         # rows returned by MySQL
frame = pandas.DataFrame(rows)   # table used by Streamlit
```

## 7. Relational design and why it is split

```mermaid
erDiagram
  PROGRAM_GROUPS ||--o{ INSTITUTIONS : contains
  PROGRAM_GROUPS ||--o{ PROGRAM_OUTCOMES : reports
  INSTITUTIONS ||--o{ INSTITUTION_YEARS : has
  INSTITUTION_YEARS ||--o{ NET_PRICES : has
  INSTITUTIONS ||--o{ INSTITUTION_OFFERINGS : offers
  FIELDS_OF_STUDY ||--o{ INSTITUTION_OFFERINGS : defines
  FIELDS_OF_STUDY ||--o{ PROGRAM_OUTCOMES : classifies
```

- `institutions`: stable branch identity and location, one row per UNITID.
- `institution_years`: values that change by reporting year.
- `net_prices`: one row per institution, year, and income band.
- `program_groups`: OPEID6 reporting groups.
- `fields_of_study`: reusable CIP4 and credential definitions.
- `institution_offerings`: bridge between a branch and a field/credential.
- `program_outcomes`: group-level debt and earnings stored once at OPEID6 grain.

`import_batches` is supporting provenance, not one of the seven analytical entities. It records source, release, SHA-256 hash, status, accepted/rejected counts, and timestamps.

## 8. Keys and relationship examples

The primary key of `institution_years` is `(unitid, data_year)`. That composite key means the same college may have many years, but it cannot have two rows for the same year.

`net_prices` has primary key `(unitid, data_year, income_band)`. Its composite foreign key `(unitid, data_year)` must match an existing institution-year row. Therefore a price cannot exist for a nonexistent college-year.

`program_outcomes` uses `opeid6`, not `unitid`, because Scorecard program outcomes may be calculated for a main-campus reporting group and repeated across branches. Storing one outcome per group prevents accidental double counting.

## 9. The six application questions

| Query | Real-world question | Main operations |
|---|---|---|
| Q1 | Which colleges in a selected peer group are within a family's reported net-price budget? | 3-table join, equality/range filters, ORDER BY, LIMIT |
| Q2 | How does net price change across income bands for one college and year? | composite-key filter, defined ordering, missingness |
| Q3 | How did one college's price and completion measures change by year? | join + LEFT JOIN, ordered history |
| Q4 | Which branches offer a selected field/credential, and what group outcomes are published? | 5-table join, branch/OPEID6 grain, DISTINCT, sorting |
| Q5 | What percentage of price measures is unavailable? | GROUP BY, conditional aggregation |
| Q6 | Which colleges meet both price and completion thresholds? | multi-predicate join, two-column ordering, LIMIT |

## 10. How to inspect MySQL directly

Open a second PowerShell in the project root:

```powershell
docker compose exec mysql mysql -ucollege_app -pcollege_app_password college_explorer
```

Try Q1 manually:

```sql
SELECT i.institution_name, np.net_price, iy.completion_rate
FROM institutions i
JOIN institution_years iy ON iy.unitid = i.unitid
JOIN net_prices np ON np.unitid = iy.unitid AND np.data_year = iy.data_year
WHERE i.state = 'CA'
  AND iy.data_year = 2024
  AND np.income_band = '$0-$30,000'
  AND np.net_price <= 30000
ORDER BY np.net_price, iy.completion_rate DESC
LIMIT 25;
```


