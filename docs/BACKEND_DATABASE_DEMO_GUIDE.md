# Backend Database Concepts and Phase II Demo Guide

This guide explains the database-focused parts of the College Cost and Student Outcomes Explorer. It is organized around the Phase II rubric: acquisition, schema, representative data, meaningful queries, physical design, query processing, a modest MongoDB comparison, and team understanding.

## 1. One-sentence project explanation

The project acquires College Scorecard data, cleans and changes it from nested/source-oriented records into well-defined relational grains, loads it reproducibly into MySQL, supports six application questions, compares alternative B+ tree index designs using `EXPLAIN ANALYZE`, and stores a small embedded subset in MongoDB to compare relational joins with document retrieval.

## 2. System architecture

```mermaid
flowchart LR
    A[College Scorecard API] --> B[Reproducible JSON snapshot]
    B --> C[Python ETL: clean, type, validate, transform]
    C --> D[(MySQL 8.4 primary database)]
    C --> E[(MongoDB 7 profile subset)]
    D --> F[Parameterized SQL Q1-Q6]
    D --> G[EXPLAIN ANALYZE and index experiments]
    D --> H[Streamlit application]
    E --> H
    H --> I[Browser at localhost:8501]
    J[Docker Compose] -. starts and networks .-> C
    J -. starts and networks .-> D
    J -. starts and networks .-> E
    J -. starts and networks .-> H
```

### What each service does

- `mysql`: system of record. It enforces the relational schema, keys, constraints, and indexes.
- `mongo`: bounded NoSQL comparison containing one embedded profile document per selected institution.
- `loader`: one-time ETL process. It waits for both databases, loads data, and exits successfully.
- `app`: Streamlit UI. It starts only after the loader succeeds and retrieves live database results.

Docker Compose gives these services a private network. The application connects to `mysql:3306` and `mongo:27017` internally. Only Streamlit is exposed to Windows at `localhost:8501`.

## 3. End-to-end data pipeline

```mermaid
flowchart TD
    A[Select states, years and required API fields] --> B[Download paginated API results]
    B --> C[Record source URL, time, release label and SHA-256]
    C --> D[Normalize identifiers and numeric types]
    D --> E[Preserve nulls and missingness reasons]
    E --> F[Separate records by their correct grain]
    F --> G[Validate natural keys and constraints]
    G --> H[Insert parent tables first]
    H --> I[Insert child and bridge tables]
    I --> J{All MySQL operations succeed?}
    J -- Yes --> K[Commit transaction]
    J -- No --> L[Rollback transaction]
    K --> M[Upsert embedded MongoDB profiles]
    M --> N[Record completed import batch]
```

### Acquisition concepts

- The API downloader selects only required fields rather than downloading every available metric.
- It uses pagination and retries HTTP 429 rate-limit responses with increasing delays.
- The working application does not call the API for each user search. It queries the loaded database, which makes results reproducible and satisfies the requirement that UI results come from the database.
- The bundled snapshot contains 50 four-year institutions from California and Texas, eight reporting years from 2017 through 2024, five income bands per institution-year, and latest field-of-study records.

### Cleaning and transformation concepts

- `UNITID`, `OPEID6`, and CIP codes are treated as character identifiers so leading zeroes are preserved.
- `NA`, `PS`, `PrivacySuppressed`, empty strings, and JSON null become SQL `NULL`, not zero.
- Missing numeric values keep a reason code such as `UNAVAILABLE_OR_SUPPRESSED`.
- Four negative source net-price anomalies remain in the raw JSON but are loaded as `NULL` with `NEGATIVE_SOURCE_VALUE_REJECTED`, because the analytical schema enforces nonnegative prices.
- Ownership codes are mapped to readable values: Public, Private nonprofit, and Private for-profit.
- Wide source columns for five income bands become five rows in `net_prices`. This makes income band a queryable attribute rather than a repeated set of columns.
- Program outcomes repeated across branches are de-duplicated at the OPEID6 reporting-group grain.

### Reproducibility and atomicity

- `import_batches` records source name, URL, release label, SHA-256 hash, timestamps, status, accepted rows, and rejected rows.
- The source hash uniquely identifies the exact snapshot.
- Loading uses upserts, so rerunning the same snapshot updates the same natural keys rather than creating duplicates. This is idempotency.
- MySQL loading runs with `autocommit=False`. All inserts are committed together; any exception triggers rollback. This is transaction atomicity: the system avoids a partially loaded relational database.
- Parents load before children, ensuring foreign keys can be satisfied.

## 4. Relational architecture and data grain

```mermaid
erDiagram
    IMPORT_BATCHES ||--o{ INSTITUTION_YEARS : loads
    PROGRAM_GROUPS ||--o{ INSTITUTIONS : contains
    PROGRAM_GROUPS ||--o{ PROGRAM_OUTCOMES : reports
    INSTITUTIONS ||--o{ INSTITUTION_YEARS : has
    INSTITUTION_YEARS ||--o{ NET_PRICES : has
    INSTITUTIONS ||--o{ INSTITUTION_OFFERINGS : offers
    FIELDS_OF_STUDY ||--o{ INSTITUTION_OFFERINGS : defines
    FIELDS_OF_STUDY ||--o{ PROGRAM_OUTCOMES : classifies
```

### Tables and why each exists

| Table | Grain - what one row means | Key | Why it is separate |
|---|---|---|---|
| `import_batches` | One attempted source load | `batch_id` | Provenance, auditability, reproducibility |
| `program_groups` | One OPEID6 reporting group | `opeid6` | Outcomes may apply to a main campus plus branches |
| `institutions` | One physical/institutional branch | `unitid` | Stable identity and geography should not repeat yearly |
| `institution_years` | One institution in one reporting year | `(unitid, data_year)` | Student size and rates change over time |
| `net_prices` | One institution-year-income band | `(unitid, data_year, income_band)` | A school/year reports different prices for different family incomes |
| `fields_of_study` | One CIP4 and credential definition | `(cip4, credential_level)` | Reusable program definition |
| `institution_offerings` | One branch offering one field/credential | `(unitid, cip4, credential_level)` | Resolves the many-to-many institution/program relationship |
| `program_outcomes` | One OPEID6-field-credential-cohort result | `(opeid6, cip4, credential_level, cohort)` | Stores group-level debt/earnings once, avoiding branch double counting |

### UNITID versus OPEID6 - the most important design decision

- UNITID identifies an institution branch.
- OPEID6 identifies a federal reporting group that can include several branches.
- School identity, location, annual measures, and offerings use UNITID.
- Program debt and earnings use OPEID6 because the source reports those outcomes at the group level.
- If group-level earnings were stored once per UNITID and later summed, the same value could be counted multiple times. The design prevents that mistake.

### Reasonable normalization without a formal normalization exercise

The course does not require a formal proof of every normal form, but the design uses the important principles:

- Stable institution attributes are separated from time-varying annual attributes.
- Repeating income-band columns become rows in a child relation.
- Reusable CIP/credential descriptions are stored once.
- The many-to-many relationship between institutions and fields is resolved with a bridge table.
- Each non-key attribute describes the entity at the table's declared grain.
- Shared OPEID6 outcomes are stored once rather than repeated for every branch.

## 5. Keys, constraints, and data types

### Primary keys

Primary keys enforce uniqueness and automatically create InnoDB B+ tree indexes. Composite keys match natural data grains. For example, `(unitid, data_year, income_band)` prevents two price rows for the same institution, year, and family-income band.

### Foreign keys

Foreign keys enforce referential integrity:

- An institution must belong to an existing OPEID6 group.
- An institution-year cannot exist without an institution.
- A price cannot exist without its institution-year.
- An offering must reference both an institution and a field definition.
- A program outcome must reference its reporting group and field definition.

Foreign keys prevent orphan rows and make the relationships explicit to both MySQL and readers of the schema.

### Check constraints

- Pell, admission, and completion rates must be between 0 and 1 or null.
- Net price, completers, debt, and earnings must be nonnegative or null.
- Invalid negative source prices are quarantined as null with a reason instead of bypassing the constraint.

### Data types

- `CHAR` is used for codes with fixed maximum form and possible leading zeroes.
- `VARCHAR` is used for names and labels.
- `SMALLINT` stores reporting years.
- `INT` stores counts such as student size.
- `DECIMAL` stores rates and money, avoiding binary floating-point rounding surprises.
- `ENUM` restricts price basis and import status to known values.
- Nullable columns distinguish unknown/unpublished from the real value zero.

### InnoDB

All tables use InnoDB because it supports transactions, foreign keys, row-level locking, crash recovery, and B+ tree indexes. The project is read-heavy after loading, but transaction support is essential for a reproducible all-or-nothing load.

## 6. Application-to-database connection

The browser never connects directly to MySQL.

1. The browser sends Streamlit the selected filters.
2. `app.py` chooses one of Q1-Q6.
3. `db.py` borrows a connection from an eight-connection MySQL pool.
4. SQL text and user values are sent separately with `%s` placeholders.
5. MySQL parses, optimizes, and executes the query.
6. Rows become a Pandas DataFrame.
7. Streamlit renders a table or chart.
8. The connection is returned to the pool.

Connection pooling avoids creating a new TCP/database connection for every click. Parameterized SQL improves safety and correctness because user values are not concatenated into SQL text. Query results are cached for 300 seconds in Streamlit to avoid repeatedly executing identical lookups during one demo.

## 7. Meaningful query workload

Always state the application question first, then explain the SQL and plan.

### Q1 - Affordability search

**Question:** Which colleges in a selected state, year, control type, and family-income band report a net price at or below the user's budget?

**Operations:**

- Three-table inner join: `institutions`, `institution_years`, `net_prices`.
- Equality filters on state, year, control, and income band.
- Range predicate `net_price <= budget`.
- Null elimination because unavailable price cannot satisfy affordability.
- `ORDER BY` price, completion rate, and name.
- `LIMIT` for a useful comparison list.

**Physical-design relevance:** The query is the main index experiment because equality predicates, a price range, and ordering interact. The index `(data_year, income_band, net_price)` can navigate to one year/band and scan the permitted price range.

### Q2 - Income-band comparison

**Question:** How does reported net price differ among income bands for one institution and one year?

**Operations:**

- Join institution identity to prices.
- Equality filter on UNITID and year.
- Retain null prices and missingness reasons.
- Order using `band_order`, which expresses semantic income order.

**Plan expectation:** The `net_prices` primary key begins with `(unitid, data_year)`, so MySQL can locate at most five relevant rows efficiently. Because `band_order` is not the next primary-key column, a tiny explicit sort may still appear.

### Q3 - Historical trend

**Question:** How did one college's net price and completion-related measures change over available years?

**Operations:**

- Join stable institution identity to annual rows.
- `LEFT JOIN` one selected price band so a year is not lost when its price is null.
- Filter by one UNITID.
- Order chronologically.

**Plan expectation:** The primary key `(unitid, data_year)` supports the equality lookup on UNITID and naturally stores matching rows in year order. The price primary key supports an exact lookup by institution, year, and band for each annual row. This is a good example of index nested-loop behavior.

### Q4 - Program and outcome search

**Question:** Which institutions offer a selected CIP field and credential, and what debt and earnings measures are published for the corresponding OPEID6 group?

**Operations:**

- Join `fields_of_study` to `institution_offerings`, then to `institutions`.
- `LEFT JOIN` program outcomes because an offering may exist even when outcomes are suppressed.
- Join outcomes using OPEID6, CIP4, and credential level.
- `DISTINCT` prevents repeated group-level values from appearing as duplicate result rows.
- Sort by earnings.

**Physical-design relevance:** `idx_offering_field(cip4, credential_level, unitid)` supports a field-led search. `idx_outcome_group(opeid6, cip4, credential_level)` supports the outcome lookup. Exact CIP4 search can use a key efficiently. The text alternative uses `LOWER(description) LIKE '%word%'`; the leading wildcard and function generally prevent ordinary B+ tree prefix lookup, so this is a natural case where an available description index may not be chosen.

### Q5 - Missingness and data quality

**Question:** What percentage of price rows is unavailable or rejected for each state, year, and income band?

**Operations:**

- Join prices to institutions for state.
- `COUNT(*)` counts all expected price rows.
- `SUM(net_price IS NULL)` conditionally counts missing rows.
- Percentage calculation.
- `GROUP BY` state, year, band, and ordering key.
- `ORDER BY` state and semantic band order.

**Query-processing relevance:** MySQL must aggregate groups and may use a temporary aggregation structure. It may sort the final groups if no index provides the complete grouping/order. This query demonstrates aggregation rather than only retrieval.

### Q6 - Balanced cost and completion search

**Question:** Which colleges simultaneously meet a maximum net-price threshold and a minimum completion threshold?

**Operations:**

- Three-table join.
- Equality filters for state, year, and band.
- Two range predicates: maximum price and minimum completion.
- Sort completion descending, then price ascending.
- Limit results.

**Plan expectation:** The price index can reduce candidates by year, band, and price, after which MySQL checks completion in `institution_years`. One index cannot fully provide the final order because ordering uses columns from two tables, so an explicit sort is plausible.

## 8. Physical database design

### Why MySQL indexes are described as B+ trees

InnoDB secondary and primary indexes are ordered tree structures. Interior pages guide the search; leaf pages contain ordered keys and row locators. A B+ tree supports:

- equality lookup;
- prefix lookup on a composite key;
- range scans such as `net_price <= 20000`;
- ordered retrieval when the requested order matches the index order.

Indexes improve reads but consume disk space and add work to inserts/updates. Therefore every index should be justified by the workload.

### Composite-index leftmost-prefix rule

For `(data_year, income_band, net_price)`, MySQL can efficiently use:

- `data_year = ?`;
- `data_year = ? AND income_band = ?`;
- `data_year = ? AND income_band = ? AND net_price <= ?`.

It generally cannot jump directly by `income_band` while ignoring the leading `data_year`. Column order matters.

Equality columns are often placed before a range column. After MySQL starts a range scan on one index part, later columns commonly cannot further narrow the same scan as effectively.

### Implemented indexes and purpose

| Index | Main purpose |
|---|---|
| `institutions(state)` | State filtering in Q1, Q5, Q6 |
| `institutions(opeid6)` | Branch-to-reporting-group joins |
| `institution_years(data_year)` | Broad year filtering/aggregation |
| `institution_years(control_name)` | Control-type filtering |
| `net_prices(data_year, income_band, net_price)` | Q1/Q6 equality plus price range |
| `fields_of_study(cip_description)` | Prefix-style description access; less useful for `%word%` search |
| `institution_offerings(cip4, credential_level, unitid)` | Field-led Q4 access and join |
| `program_outcomes(cip4, credential_level, median_earnings)` | Field outcomes and earnings order/filter possibilities |
| `program_outcomes(opeid6, cip4, credential_level)` | Branch group to outcome lookup |

Primary and foreign-key indexes also support exact parent/child lookups.

### Selectivity

Selectivity describes how much a predicate reduces the relation. A $10,000 budget may match few price rows and make an index range scan attractive. A $60,000 budget may match most rows, reducing the value of the index. MySQL may reject an available index when scanning many index entries plus fetching table rows costs more than a table scan.

## 9. Required physical-design experiment

Run before the demo:

```powershell
docker compose exec app python -m experiments.run_q1_experiment
```

The script tests the identical Q1 SQL under four designs:

1. No additional `net_prices` search index.
2. `(data_year, income_band, net_price)`.
3. `(income_band, data_year, net_price, unitid)`.
4. `(data_year, net_price, income_band, unitid)`.

It tests two budgets, $10,000 and $60,000, to vary selectivity. For every condition it performs one warm-up plus at least seven measured executions and saves the median, minimum, maximum, returned rows, table sizes, and full `EXPLAIN ANALYZE` plan in `experiments/results/q1_results.json`. It restores the normal application index afterward.

### What to compare

- Did the plan show a table scan, index lookup, or index range scan?
- Which relation was the outer input of the join?
- Which keys were used for inner lookups?
- How many rows were estimated and actually processed?
- How many loops occurred?
- Did MySQL perform an explicit sort?
- Did the narrow and broad budgets choose different access paths?
- Did an available index get rejected?
- Did the plan improve even if wall-clock timings were close on the small dataset?

Do not announce a winning index before running the experiment. Use measured evidence from the final machine.

## 10. Reading `EXPLAIN ANALYZE`

- **Cost/estimated rows:** optimizer prediction before executing the query.
- **Actual time:** measured start/end time for the iterator.
- **Actual rows:** rows produced by that iterator.
- **Loops:** number of times the iterator ran, often because it is the inner side of a nested-loop join.
- **Table scan:** reads the relation without a selective index path.
- **Index lookup:** navigates to one key or small set of keys.
- **Index range scan:** scans a bounded ordered interval.
- **Filter:** evaluates a predicate after rows are reached.
- **Sort:** creates requested order because the chosen access path does not already provide it.
- **Aggregate/temporary operation:** combines rows into groups or removes duplicates.

Estimated-versus-actual row differences matter. A large error can cause the optimizer to choose a join order or access path that looked cheap statistically but processes more rows in reality.

## 11. Query-processing algorithms: theory versus MySQL's choice

For an equi-join, a database system could theoretically use:

- simple or block nested-loop join;
- index nested-loop join;
- hash join;
- sort-merge join.

For this project, small relations plus primary/foreign-key indexes make index nested-loop plans plausible: MySQL gets candidate rows from one table and performs indexed lookups in the related table. If indexes are removed and both inputs are scanned, MySQL 8 may consider a hash join for an equi-join. Sort-merge is a useful theoretical comparison but should not be claimed as MySQL's actual algorithm unless the plan explicitly supports that conclusion.

For ordering, MySQL can either read rows in index order or explicitly sort them. Q1/Q6 order by columns from different tables, so a single index usually cannot provide the entire requested order. If the sort fits memory it is an internal sort; if it exceeds memory and spills, it behaves as an external/disk-assisted sort. Do not claim a spill without evidence.

For aggregation, Q5 can be implemented with ordered grouping or a temporary/hash-like aggregation structure. Use the actual plan to say what MySQL chose.

The correct presentation language is: "These algorithms could implement the operation; our `EXPLAIN ANALYZE` shows that MySQL actually chose ... because ..."

## 12. Views

- `v_college_year_price` predefines the common institution-year-price join.
- `v_program_search` predefines the branch, field, and group-outcome relationship.

Views provide a reusable logical interface and centralize join semantics. They do not automatically store duplicate result data; ordinary MySQL views are saved query definitions, not materialized views.

## 13. Validation evidence

Run:

```powershell
docker compose exec app python -m etl.validate
```

The validation reports row counts and fails if it finds:

- institution-years without institutions;
- prices without institution-years;
- rates outside 0 through 1;
- negative prices, debt, or earnings.

Known loaded counts are:

- 50 institutions;
- 400 institution-years;
- 2,000 price rows;
- 4,334 institution offerings;
- 4,334 de-duplicated program-outcome keys before loading collisions/upserts.

Record the live `fields_of_study` and `program_outcomes` counts from validation for the demo rather than memorizing an unverified value.

## 14. Database size

The rubric asks for approximate size. Run this inside the MySQL prompt:

```sql
SELECT
    table_name,
    table_rows,
    ROUND(data_length / 1024 / 1024, 2) AS data_mb,
    ROUND(index_length / 1024 / 1024, 2) AS index_mb,
    ROUND((data_length + index_length) / 1024 / 1024, 2) AS total_mb
FROM information_schema.tables
WHERE table_schema = 'college_explorer'
ORDER BY (data_length + index_length) DESC;

SELECT
    ROUND(SUM(data_length + index_length) / 1024 / 1024, 2) AS database_total_mb
FROM information_schema.tables
WHERE table_schema = 'college_explorer';
```

Open the prompt with:

```powershell
docker compose exec mysql mysql -ucollege_app -pcollege_app_password college_explorer
```

Do not guess the size; record the live result.

## 15. MongoDB subset

MongoDB stores a `college_profiles` collection. One document embeds:

- institution identity and control;
- an `annual_metrics` array;
- a nested net-price map for each year;
- a `programs` array containing CIP, credential, debt, and earnings summaries.

Representative indexes support state/price access and program CIP/credential access.

### Representative operations

```javascript
db.college_profiles.findOne({_id: "110635"})
```

retrieves a complete college profile without joins.

```javascript
db.college_profiles.find(
  {
    state: "CA",
    annual_metrics: {
      $elemMatch: {
        year: 2024,
        "net_prices.income_0_30000": {$lte: 20000}
      }
    }
  },
  {name: 1, state: 1, "annual_metrics.$": 1}
)
```

performs a comparable state/year/income-band affordability search on embedded documents.

### MySQL versus MongoDB

| Topic | MySQL normalized model | MongoDB embedded profile |
|---|---|---|
| Representation | Multiple related tables | One nested profile document |
| Complete profile read | Requires joins | Often one document read |
| Integrity | PK, FK, CHECK, ENUM constraints | More responsibility in loader/application validation |
| Shared OPEID6 outcome | Stored once | May be repeated across profile documents |
| Update shared fact | One authoritative row | Multiple embedded copies may need updating |
| Flexible nested fields | Schema change is explicit | Easier to add nested fields |
| Cross-college aggregation | Natural with SQL GROUP BY | Aggregation pipeline is possible but more document-oriented |
| Best fit here | Primary analytical system | Modest whole-profile comparison |

The point is not that one database is always better. MySQL fits integrity, reusable relationships, joins, and controlled physical-design experiments. MongoDB fits retrieving a complete nested profile. The project intentionally does not reproduce every MySQL table/query in MongoDB.

