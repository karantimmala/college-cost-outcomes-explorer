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

## 16. Recommended 12-15 minute database-focused demo

### 0:00-1:00 - Problem

Explain that cost, completion, programs, debt, and earnings have different identifiers, years, grains, and missingness. State that MySQL is the primary system and Streamlit is only a demonstration layer.

### 1:00-3:00 - Acquisition and transformation

Show the raw snapshot, `import_batches`, and the validation output. Explain identifier preservation, null handling, negative anomaly quarantine, grain conversion, source hash, transaction, rollback, and idempotent upsert.

### 3:00-6:00 - Schema

Show the ER diagram. Explain every table briefly, then spend most time on:

- stable versus annual institution data;
- price-band child rows;
- the offering bridge table;
- UNITID branch versus OPEID6 outcome group;
- composite keys and foreign keys.

Show live row counts and database size.

### 6:00-9:00 - Meaningful workload

Run Q1, Q3, Q4, and Q5. For each, say the question first. Identify selection, join, left join, ordering, range, aggregation, and null preservation.

### 9:00-13:00 - Physical design and query processing

Show the Q1 SQL, index alternatives, two budgets, seven-run medians, and actual plans. Discuss B+ trees, composite column order, selectivity, index range access, join order, nested-loop lookups, sorting, estimated versus actual rows, and why an index may be rejected.

### 13:00-14:00 - MongoDB

Expand one MongoDB document. Compare one-document retrieval with relational joins and explain duplication/update/integrity tradeoffs.

### 14:00-15:00 - Findings and limitations

State only findings supported by the measured plans. Mention the sample size and null/suppression limitation honestly. Explain how additional states/records would strengthen timing comparisons without changing the schema.

## 17. Likely questions and strong answers

**Why not put everything in one table?**  
It would repeat names and locations across years and bands, create many null/repeating columns, mix UNITID and OPEID6 grains, and risk double-counting outcomes. Separate relations preserve one meaning per row and enforce relationships.

**Why use composite keys?**  
Uniqueness exists at a combination of business attributes. A college can have many years, but only one row for a given college-year. A college-year can have many bands, but only one row per band.

**Why are codes stored as characters?**  
They are identifiers, not quantities, and may contain leading zeroes. Arithmetic on them is meaningless.

**Why use `LEFT JOIN` in Q3/Q4?**  
We want to retain the parent fact—an annual row or program offering—even when a nullable price/outcome is unavailable. An inner join would incorrectly hide it.

**Why is missing not zero?**  
Zero is a real measured value. Null means unavailable, suppressed, or rejected. Converting null to zero would bias affordability, averages, rankings, and coverage.

**Why have both UNITID and OPEID6?**  
UNITID represents branches; OPEID6 represents outcome reporting groups. Using the documented grain prevents repeated group-level outcomes from being summed across branches.

**What makes loading reproducible?**  
The exact raw snapshot is retained, hashed, labeled, and logged. The same transformation and schema run in containers. Natural keys plus upserts make reruns idempotent.

**Why might MySQL ignore an index?**  
If a predicate matches a large share of rows, scanning the index and then fetching table rows can cost more than a table scan. An index can also be unusable because the query skips its leading column, applies a function, or starts a `LIKE` pattern with `%`.

**Can the Q1 index eliminate sorting?**  
It can help filter by year, band, and price, and may provide partial price order. But the complete order also includes completion rate and institution name from other tables, so MySQL may still explicitly sort.

**Which join algorithm did MySQL use?**  
Answer from the saved `EXPLAIN ANALYZE`, not from memory. State the theoretical choices, then point to the actual iterators, keys, rows, and loops.

**Why include MongoDB?**  
To demonstrate a meaningful representation tradeoff. The embedded profile makes a complete-college read convenient, while the MySQL model provides stronger integrity and avoids shared-fact duplication.

**Why is the UI simple?**  
The course grades database design, implementation, physical design, and query processing more heavily. The UI exists to submit filters, execute live queries, and display evidence.

## 18. Required work before November 24

1. Run `python -m etl.validate` inside the app container and save the output.
2. Run the Q1 experiment and save `q1_results.json`.
3. Record the database-size query output.
4. Choose predicate values that return useful rows for Q1, Q3, Q4, and Q5.
5. Annotate at least two `EXPLAIN ANALYZE` plans.
6. Write the actual medians into the presentation; never invent them.
7. Rehearse both teammates explaining the entire schema, UNITID/OPEID6 distinction, constraints, index experiment, and MongoDB tradeoff.
8. Keep an offline copy of the repository and experiment evidence.

## 19. Direct mapping to every Phase II requirement

### A. Data acquisition

**What to show:**

- `data/raw/scorecard_sample.json`.
- `etl/download_scorecard_api.py`.
- `etl/transform.py`.
- The latest row in `import_batches`.
- Output from `python -m etl.validate`.

**What to say:**

> Our source is the U.S. Department of Education College Scorecard API. We request only the fields needed for institutional identity, eight annual reporting years, five income-band prices, admissions, completion, Pell share, program identity, program debt, and program earnings. We retain a raw JSON snapshot and record its URL, release label, time, and SHA-256 hash. The transformation preserves identifiers as strings, converts unavailable values to SQL NULL with reason codes, changes repeated income-band columns into rows, separates branch-level UNITID records from OPEID6 group outcomes, and validates ranges before loading.

You do not need to explain every line of Python. Explain the stages, data-grain changes, validation rules, and why the process is reproducible.

### B. Database

**What to show:**

- ER diagram.
- `SHOW TABLES;`.
- `SHOW CREATE TABLE net_prices;` or `institution_years`.
- Live row counts.
- Live database-size query.

**What to say:**

> MySQL is our primary database. The schema contains seven analytical entities plus an import-batch provenance table. Stable institution identity is separated from annual data. Net price is stored at institution-year-income-band grain. Institution offerings use UNITID, while program debt and earnings use OPEID6 because the source reports some outcomes at a group level. Composite primary keys enforce each natural grain, and foreign keys prevent orphan rows.

### C. Query workload

**What to show:** Q1, Q3, Q4, and Q5 are the best representative set.

**What to say before each query:**

1. State the user/application question.
2. State why the question matters.
3. Identify tables and operations.
4. Run the query.
5. Explain one result and its missingness/year/cohort context.

Avoid beginning with SQL syntax. The course explicitly requires the real-world question first.

### D. Physical-design experiment

**What to show:** `q1_results.json`, two index definitions, two `EXPLAIN ANALYZE` plans, and the median timing comparison.

**What to say:**

> We held the SQL, data, and predicates constant while changing only the physical index design. We compared no additional search index with three composite column orders. We also used a narrow and broad budget to change selectivity. Each condition had a warm-up and at least seven measured runs; we report the median instead of one possibly noisy execution.

### E. Query processing

**What to show:** One annotated Q1 plan and, if time permits, Q3 or Q5.

**What to say:**

> We read the plan from the bottom/inner access operations toward the final result. We identify the first relation, access method, join lookups, filters, actual versus estimated rows, loops, and sorting. We connect those observations to B+ tree access, selectivity, composite-index order, nested-loop or hash behavior, and relation size.

### F. NoSQL

**What to show:** Expand one profile in the Data Quality tab or run `findOne` in `mongosh`.

**What to say:**

> MongoDB is intentionally a bounded comparison, not a second implementation of the whole system. A complete college profile embeds annual metrics, prices, and program summaries. It is convenient for one-profile retrieval, while MySQL provides stronger referential integrity and avoids duplicating shared OPEID6 outcome facts.

### G. Team understanding

Both Rohith and Karan must be able to explain:

- the complete pipeline;
- every table and key;
- UNITID versus OPEID6;
- all six application questions;
- the physical-design experiment;
- how to read the selected execution plans;
- MySQL versus MongoDB tradeoffs;
- limitations and future improvements.

### H. Demo readiness

The UI is working, but readiness also requires saved experiment output, database-size evidence, tested query parameters, and a rehearsed backup plan. A working UI alone does not satisfy the database-focused rubric.

## 20. Exact 15-minute speaking script

The following script can be rehearsed nearly word for word. Replace bracketed measurement placeholders with actual values from the final machine.

### 0:00-0:45 - Opening - either teammate

> Our project is the College Cost and Student Outcomes Explorer. It helps prospective students, families, advisers, and researchers compare colleges using reported family-income net price, completion, academic programs, debt, and earnings. These measures come from different source grains, years, and identifiers and contain missing or suppressed values. Our main contribution is therefore not the user interface; it is the reproducible database pipeline, relational design, meaningful SQL workload, and physical-design analysis.

### 0:45-2:15 - Architecture - Rohith

> The official College Scorecard data is downloaded into a retained JSON snapshot. A Python ETL process cleans and separates the records by their correct grain. MySQL 8.4 is the primary system of record. MongoDB contains a bounded embedded-profile comparison. Streamlit sends parameterized SQL to MySQL and displays the returned rows. Docker Compose creates a private network, waits for healthy databases, runs the loader, and starts the application only after loading succeeds.

Point to the architecture diagram and emphasize that browser searches never call the public API directly.

### 2:15-3:45 - Acquisition and transformation - Rohith

> We selected 50 four-year institutions from California and Texas, eight reporting years from 2017 through 2024, five income bands per institution-year, and the latest field-of-study programs. The raw snapshot is retained and identified by SHA-256. We preserve UNITID, OPEID6, and CIP codes as character identifiers. Unavailable values become SQL NULL with a reason code, never zero. Four negative source net-price anomalies remain auditable in raw JSON but become NULL with a rejection reason because the database enforces nonnegative analytical prices. The loader is transactional and idempotent: an error rolls back the relational load, and rerunning the same natural keys does not create duplicates.

Show `import_batches` and validation output.

### 3:45-6:15 - Schema and relationships - Rohith

> The central design principle is one clear grain per table. `institutions` stores one UNITID branch. `institution_years` stores one branch in one year. `net_prices` stores one branch-year-income band. `fields_of_study` stores reusable CIP and credential definitions. `institution_offerings` resolves the many-to-many relationship between branches and programs. `program_groups` stores OPEID6 groups, and `program_outcomes` stores group-level outcomes once per field, credential, and cohort.

> UNITID and OPEID6 are deliberately separate. UNITID identifies a branch; OPEID6 can represent a reporting group containing multiple branches. If we stored and summed an OPEID6 outcome once for every branch, we could double count the same published debt or earnings value.

> Composite primary keys match these natural grains. Foreign keys prevent orphan rows. CHECK constraints enforce valid rates and nonnegative analytical amounts. DECIMAL is used for money and rates, and SQL NULL is retained for missing values.

Show the ER diagram, `SHOW TABLES`, counts, and the measured database size `[DATABASE_TOTAL_MB]`.

### 6:15-8:45 - Query workload - Karan

Run the following four examples.

**Q1 introduction:**

> The first question is: which colleges in a selected peer group report a net price below a family's budget? This joins institutions, annual measures, and income-band prices. It uses equality predicates for state, year, control, and band, followed by a price range and ordering.

Suggested parameters: California, 2024, Public, `$0-$30,000`, maximum price `$30,000`.

**Q3 introduction:**

> The third question asks how one college's selected price and completion measures changed across years. The `(unitid, data_year)` primary key supports institution-specific history. We use a LEFT JOIN so a year remains visible even when its selected price is unavailable.

**Q4 introduction:**

> The fourth question asks which institutions offer a selected program and what group-level debt and earnings measures are available. This query crosses branch and OPEID6 grains. Offerings use UNITID, but outcomes join through OPEID6, CIP, and credential. The left join retains offerings with missing outcomes.

Suggested search: `Computer` or CIP4 `1101`.

**Q5 introduction:**

> The fifth question measures data quality: what percentage of expected price rows is unavailable for each state, year, and income band? It demonstrates GROUP BY, conditional aggregation, percentage calculation, and ordering.

### 8:45-12:30 - Physical design and query processing - shared

> Our main experiment uses Q1 because it combines equality filtering, a price range, joins, and ordering. We compare four physical designs: no additional search index, `(data_year, income_band, net_price)`, `(income_band, data_year, net_price, unitid)`, and `(data_year, net_price, income_band, unitid)`.

> A composite B+ tree is ordered from its leftmost column. Equality columns before the range generally narrow the scan. Once the optimizer uses a range on one index part, later columns often cannot narrow the same scan as effectively. We also compare a $10,000 budget with a $60,000 budget. The narrow predicate is more selective; the broad predicate may make an index less beneficial.

Then present actual evidence:

> With `[INDEX_DESIGN_A]` and budget `[BUDGET]`, the median of seven runs was `[MEDIAN_A]` milliseconds. The plan used `[ACCESS_METHOD_A]`, examined/produced `[ROWS_A]` rows, and showed `[SORT_A]`. Under `[INDEX_DESIGN_B]`, the median was `[MEDIAN_B]`, and the important plan change was `[PLAN_CHANGE]`.

> Theoretical choices include nested-loop, index nested-loop, hash join, and sort-merge. We did not force an algorithm. The actual plan shows `[ACTUAL_JOIN_METHOD]`, which is reasonable because `[EVIDENCE_BASED_REASON]`.

Do not fill these placeholders until `q1_results.json` exists.

### 12:30-13:45 - MongoDB comparison - Karan

> MongoDB stores one embedded college profile with stable identity, annual metrics, nested income-band prices, and program summaries. A complete profile can be retrieved without relational joins. However, shared outcomes may be duplicated between documents, and integrity is more dependent on application logic. MySQL stores shared facts once and enforces primary, foreign-key, and check constraints. MongoDB is therefore a useful bounded profile-retrieval comparison, while MySQL remains the primary analytical database.

Show one expanded MongoDB profile.

### 13:45-15:00 - Findings, limitations, close - both

> Our main database-design finding is that correct grain matters as much as SQL syntax. UNITID and OPEID6 cannot be treated as interchangeable. Missing values must not become zero. Composite-index order and predicate selectivity influence MySQL's access path, and an available index is not guaranteed to improve a query.

> Current limitations are that the demonstration snapshot contains 50 institutions rather than the 200-500 profile target proposed initially, API nulls do not distinguish every original suppression reason, and performance timings on a small dataset may be close. The schema and loader can expand to more pages and states without redesign. We present the current measurements honestly and do not make causal claims about student outcomes.

> This concludes the working database demonstration. Both team members are prepared to explain the complete pipeline, schema, workload, execution plans, and relational-versus-document tradeoffs.

## 21. Expected instructor questions and model answers

### Problem, data, and scope

**1. What problem are you solving?**  
College comparison requires cost, completion, program, debt, and earnings measures that come from different years and grains and frequently contain missing values. We organize them into a consistent database that supports transparent, reproducible comparisons.

**2. Who are the intended users?**  
Prospective students, families, advisers, and researchers. The system shows aggregate published measures; it does not predict an individual's aid, graduation probability, debt, or salary.

**3. Why is this a database project rather than a data-analysis project?**  
The core work is source acquisition, grain analysis, relational modeling, constraints, reproducible loading, meaningful SQL joins and aggregation, physical index alternatives, `EXPLAIN ANALYZE`, and a controlled relational-versus-document comparison. Charts only display database results.

**4. What is your data source?**  
The U.S. Department of Education College Scorecard API. We retain a local JSON snapshot so the demo is reproducible and does not depend on live API availability.

**5. Why did you use an API snapshot instead of querying the API from the UI?**  
A live API would make results dependent on network state and source changes, and it would bypass our database. Loading a fixed snapshot lets MySQL enforce the schema and lets all searches and experiments use identical data.

**6. How much data do you have?**  
Fifty institutions, 400 institution-years, 2,000 expected income-band price rows, and 4,334 institution-program offerings. We will report the live field and outcome counts and database size from validation rather than guessing.

**7. Your proposal mentioned 200-500 MongoDB profiles. Why are there 50?**  
The Phase II implementation uses a smaller controlled two-state snapshot for reliable loading and demonstration. It still produces thousands of child rows and exercises all relationships and queries. This is a limitation relative to the proposal; the downloader supports additional pages, and expanding to 200 profiles is a planned improvement, especially for stronger performance timing.

**8. Is 50 institutions enough for a physical-design experiment?**  
It is enough to demonstrate access paths, join structure, sorting, and index choice, but absolute timing differences may be small. We therefore emphasize `EXPLAIN ANALYZE`, rows processed, loops, and plan changes, and we state the sample-size limitation honestly. A larger official snapshot would strengthen timing evidence.

**9. Why only California and Texas?**  
They provide a bounded two-state peer set with varied public and private institutions while keeping the classroom demo reproducible. The schema is state-independent and the downloader accepts more states.

**10. Why eight years?**  
Eight years are sufficient to demonstrate time-varying institution measures and historical queries while keeping the snapshot manageable.

### Cleaning, missingness, and reproducibility

**11. How do you handle missing values?**  
Unavailable, suppressed, empty, or null source values become SQL NULL and keep a reason code. We never convert them to zero because zero is a real value and would distort comparisons and aggregates.

**12. Why is a missingness code necessary if the value is already NULL?**  
NULL says the numeric value is absent; the reason code records whether it was unavailable/suppressed or rejected for a validation rule. This supports data-quality queries and transparent interpretation.

**13. Why were negative net prices rejected?**  
The analytical schema defines net price as nonnegative. Four negative source anomalies remain in the raw snapshot for auditability but load as NULL with `NEGATIVE_SOURCE_VALUE_REJECTED`. This protects the constraint without silently changing them to zero.

**14. How is the load reproducible?**  
We retain the source snapshot, URL, release label, timestamp, and SHA-256. The same containerized transformation and schema can be rerun. Natural keys and upserts make reruns idempotent.

**15. What happens if loading fails halfway?**  
MySQL autocommit is disabled. The loader commits only after all parent and child operations succeed. An exception rolls back the transaction, preventing a partially loaded relational database.

**16. Why load parent tables first?**  
Foreign keys require referenced parent rows to exist before child rows. The order is groups and definitions, institutions, annual records, prices, offerings, and outcomes.

**17. What does idempotent mean?**  
Running the same load multiple times produces the same logical database state rather than duplicated rows. Upserts use natural primary/unique keys to update existing records.

**18. How do you validate the data?**  
We check row counts, orphan institution-years, orphan prices, rate ranges, and negative analytical amounts. Database PK, FK, CHECK, ENUM, and NOT NULL constraints provide a second enforcement layer.

### Schema and modeling

**19. Why not store everything in one table?**  
One table would mix branch, year, income-band, offering, and group-outcome grains. It would repeat names across many rows, create update anomalies, and risk double-counting OPEID6 outcomes.

**20. What is the grain of `institutions`?**  
One UNITID branch.

**21. What is the grain of `institution_years`?**  
One UNITID in one reporting year.

**22. What is the grain of `net_prices`?**  
One UNITID, reporting year, and family-income band.

**23. What is the grain of `program_outcomes`?**  
One OPEID6 group, CIP4 field, credential level, and cohort.

**24. Why separate institution and annual tables?**  
Name and location are relatively stable, whereas size, control-related reporting, admissions, Pell share, and completion change by year. Separation avoids repeating stable attributes and supports clean history.

**25. Why make income band a row instead of five columns?**  
It produces a consistent child grain, supports filtering/grouping across bands, preserves missingness per band, and avoids schema changes if more bands appear.

**26. Why is `institution_offerings` needed?**  
Institutions can offer many fields, and the same field can be offered by many institutions. The bridge table resolves this many-to-many relationship and stores branch-specific completer counts.

**27. Explain UNITID versus OPEID6.**  
UNITID identifies an institution branch. OPEID6 identifies a reporting group that may include several branches. Branch identity and offerings use UNITID; group-level debt and earnings use OPEID6.

**28. What error occurs if you ignore UNITID/OPEID6 grain?**  
The same group-level outcome can be repeated once for every branch and then incorrectly counted or summed multiple times.

**29. Why use composite primary keys?**  
The business uniqueness is a combination of attributes. For example, a UNITID can have many years but only one row in a specific year; a college-year can have many bands but only one row for each band.

**30. Why use foreign keys?**  
They enforce valid relationships and prevent orphan children, such as a price for a nonexistent institution-year.

**31. Why store identifiers as CHAR instead of integers?**  
They are codes, not quantities, may have leading zeroes, and are never used in arithmetic.

**32. Why use DECIMAL instead of FLOAT?**  
DECIMAL represents money and rates with predictable decimal precision instead of binary floating-point approximation.

**33. What does SQL NULL mean here?**  
The value is unknown, unavailable, suppressed, or rejected. It is not equivalent to zero and is treated explicitly in queries.

**34. Is the schema normalized?**  
The course does not require a formal normalization proof, but the schema separates stable and repeating facts, resolves the many-to-many relationship, stores each fact at one declared grain, and avoids repeating shared outcomes.

**35. What is the purpose of `import_batches`?**  
It records provenance, hash, timing, status, accepted/rejected counts, and makes the load process auditable.

**36. What are the views for?**  
They save common join definitions and provide a reusable logical interface. They are ordinary views, not duplicated/materialized result tables.

### Queries

**37. Why are these queries meaningful rather than checklist queries?**  
Each corresponds to a real comparison task: affordability, price-band differences, history, program availability/outcomes, data coverage, or balancing price and completion.

**38. Why use an inner join in Q1?**  
Q1 needs an institution, a comparable annual row, and a reported price. A missing joined record cannot answer affordability.

**39. Why use a LEFT JOIN in Q3?**  
We want to preserve an institution-year even when the selected income-band price is missing.

**40. Why use a LEFT JOIN in Q4?**  
An institution can offer a program even when debt or earnings are unavailable or suppressed. An inner join would hide that real offering.

**41. Why does Q4 use DISTINCT?**  
The query crosses branch offerings and group outcomes. DISTINCT prevents duplicate output rows caused by matching repeated relationships; we also avoid aggregating/summing group outcomes.

**42. How does Q5 count null values?**  
`COUNT(*)` counts expected rows, while `SUM(net_price IS NULL)` treats the Boolean condition as one for missing rows and zero otherwise. Their ratio gives the unavailable percentage.

**43. Why use LIMIT?**  
It produces a practical comparison list and prevents the UI from rendering an unnecessarily large result. It does not replace proper filtering or indexing.

**44. How do you prevent SQL injection?**  
Queries use placeholders and send parameter values separately through the MySQL connector. User values are not concatenated into SQL strings.

**45. What is connection pooling?**  
The application maintains a reusable pool of MySQL connections. Each query borrows and returns a connection instead of performing a new authentication/TCP setup for every click.

### Indexes and physical design

**46. What is a B+ tree index?**  
It is an ordered, balanced tree whose internal pages guide lookup and whose leaf pages contain ordered keys and row references. It supports equality, ranges, and compatible ordering.

**47. What is selectivity?**  
The fraction of relation rows that satisfy a predicate. A predicate matching few rows is highly selective and often makes index access attractive.

**48. What is the leftmost-prefix rule?**  
For index `(A,B,C)`, MySQL can efficiently use searches beginning with A, then A+B, then A+B+C. A search using only B usually cannot navigate directly to the relevant interval.

**49. Why put equality columns before a range?**  
Equality conditions narrow the tree to a precise prefix. The following range then scans only that prefix interval. After a range begins, later columns are often less useful for narrowing access.

**50. Why compare different column orders?**  
The same columns in a different order create different physical orderings and usable prefixes. We want evidence for which ordering supports the actual workload.

**51. Why could MySQL reject an available index?**  
If most rows qualify, index traversal plus table-row fetches may cost more than a table scan. Statistics, relation size, a function on the column, a leading wildcard, or an unusable leftmost prefix can also make the index unattractive.

**52. Does Q1's index completely satisfy ORDER BY?**  
Not necessarily. It can help filter and may provide price order, but completion rate and institution name come from other tables. MySQL may still perform an explicit final sort.

**53. What is a covering index?**  
A covering index contains every column needed for filtering and output, allowing an index-only read. Our alternatives include `unitid` to help the join, but Q1 still needs institution name and completion from other tables, so it is not fully covered by the price index.

**54. What is the cost of adding indexes?**  
Additional disk space, cache consumption, and maintenance work during inserts, updates, and deletes. That is why an index must be justified by a workload.

**55. Why use median of seven runs?**  
One timing can be affected by scheduling, caching, or background work. The median reduces sensitivity to unusual slow or fast runs.

**56. Why perform a warm-up?**  
The first execution can include cold-page or initialization effects. A warm-up makes measured runs more comparable, although cache state must still be reported honestly.

### EXPLAIN and query processing

**57. What is the difference between EXPLAIN and EXPLAIN ANALYZE?**  
EXPLAIN reports the optimizer's estimated plan without fully executing the query. EXPLAIN ANALYZE executes it and adds actual timing, rows, and loops.

**58. Why compare estimated and actual rows?**  
Large differences indicate inaccurate cardinality estimates, which can lead to a poor join order or access-method choice.

**59. What does loops mean?**  
It is how many times an iterator executes. Inner operations in a nested-loop join may execute once for each row from the outer input.

**60. What join algorithms are possible?**  
Nested loop, index nested loop, hash join, and theoretically sort-merge join. We discuss these possibilities but identify MySQL's actual choice from the plan.

**61. What join is likely here?**  
With small relations and indexed PK/FK lookups, an index nested-loop pattern is plausible. We must confirm it from the actual plan rather than claiming it in advance.

**62. What is an explicit sort or filesort?**  
MySQL must create the requested order because the chosen access path does not already produce it. `filesort` is MySQL's sorting algorithm name and does not automatically mean a disk spill.

**63. Internal versus external sorting?**  
Internal sorting fits in memory. External sorting uses disk-assisted runs/merging when data exceeds available memory. We should not claim a spill unless measurements or plan/status evidence show it.

**64. How can GROUP BY be executed?**  
Using ordered input, a temporary aggregation structure, or hash-like aggregation depending on MySQL's plan and data. Q5 is the representative aggregation query.

**65. Why does relation size matter?**  
An access method that is efficient for 2,000 rows may behave differently for millions. Optimizer cost decisions depend on rows, selectivity, page I/O, memory, and available indexes.

### MongoDB

**66. What is stored in MongoDB?**  
One `college_profiles` document per selected institution, embedding annual metrics, income-band prices, and program summaries.

**67. Why embed instead of use MongoDB references?**  
The comparison targets whole-profile retrieval. Embedding keeps related profile data together and demonstrates the document-model tradeoff clearly.

**68. What is the main MongoDB advantage here?**  
A complete college profile can often be retrieved in one document operation without relational joins.

**69. What is the main disadvantage?**  
Shared OPEID6 outcome facts can be duplicated between profile documents, making integrity and updates more application-dependent.

**70. Why is MongoDB scope modest?**  
The course emphasizes MySQL and query processing. The MongoDB subset exists to demonstrate representation and operation differences, not to recreate the full relational system.

**71. How do MongoDB and MySQL enforce integrity differently?**  
MySQL uses PK, FK, CHECK, ENUM, and transaction constraints centrally. MongoDB can validate documents, but cross-document relationships and shared-fact consistency are usually more dependent on application/loader logic.

### Architecture, operations, and limitations

**72. Why Docker?**  
It fixes database/runtime versions, creates reproducible services, provides private service networking, persistent volumes, and health-controlled startup order.

**73. Does Docker replace database design?**  
No. Docker only packages and runs services. The relational schema, constraints, SQL, indexes, transactions, and plans remain the substantive database work.

**74. What happens when the computer restarts?**  
Docker volumes retain MySQL and MongoDB data. Start Docker Desktop and run `docker compose up -d`. The idempotent loader can safely recheck/upsert the snapshot.

**75. Why is the UI simple?**  
The rubric gives much more weight to database implementation, physical design, and query processing. The UI exists to provide inputs and demonstrate live database operations.

**76. Is this a CRUD application?**  
No, and the guide says full CRUD is not required unless it is natural to the application. Official metrics are maintained through controlled batch loads rather than manual user edits.

**77. What are the main limitations?**  
Small two-state sample, API nulls combining unavailable and suppressed reasons, program metrics with cohort/time limitations, and no causal interpretation of outcomes. Performance findings may not generalize to much larger relations.

**78. What would you improve next?**  
Load 200-500 official profiles or selected bulk releases, preserve exact PS versus NA codes from bulk files, compare more join/index alternatives, automate plan annotation, and add carefully selected statistics/coverage reporting.

**79. What did each member contribute?**  
Rohith focused on institution acquisition, net-price transformations, MySQL schema/loader, and affordability/history analysis. Karan focused on field-of-study acquisition, program transformations, MongoDB, program search, and application/performance sections. ER design, validation, queries, plan interpretation, rehearsal, and final editing are shared.

**80. Can both team members explain the whole project?**  
Yes. Division of primary responsibility does not divide understanding. Both members should be able to explain the source, every table/key, every query question, the physical experiment, and the MySQL/MongoDB tradeoff.

## 22. Live commands and SQL evidence

### Start and check services

```powershell
docker compose up -d
docker compose ps
```

### Validate the loaded database

```powershell
docker compose exec app python -m etl.validate
```

### Run physical-design evidence

```powershell
docker compose exec app python -m experiments.run_q1_experiment
```

### Open MySQL

```powershell
docker compose exec mysql mysql -ucollege_app -pcollege_app_password college_explorer
```

### Schema and counts

```sql
SHOW TABLES;
SHOW CREATE TABLE institutions;
SHOW CREATE TABLE institution_years;
SHOW CREATE TABLE net_prices;
SHOW INDEX FROM net_prices;

SELECT 'institutions' AS relation_name, COUNT(*) AS row_count FROM institutions
UNION ALL SELECT 'institution_years', COUNT(*) FROM institution_years
UNION ALL SELECT 'net_prices', COUNT(*) FROM net_prices
UNION ALL SELECT 'fields_of_study', COUNT(*) FROM fields_of_study
UNION ALL SELECT 'institution_offerings', COUNT(*) FROM institution_offerings
UNION ALL SELECT 'program_outcomes', COUNT(*) FROM program_outcomes;
```

### Approximate database size

```sql
SELECT
  table_name,
  table_rows,
  ROUND(data_length/1024/1024,2) AS data_mb,
  ROUND(index_length/1024/1024,2) AS index_mb,
  ROUND((data_length+index_length)/1024/1024,2) AS total_mb
FROM information_schema.tables
WHERE table_schema='college_explorer'
ORDER BY data_length+index_length DESC;
```

### Q1 plan

```sql
EXPLAIN ANALYZE
SELECT i.institution_name, np.net_price, iy.completion_rate
FROM institutions i
JOIN institution_years iy ON iy.unitid=i.unitid
JOIN net_prices np ON np.unitid=iy.unitid AND np.data_year=iy.data_year
WHERE i.state='CA'
  AND iy.data_year=2024
  AND iy.control_name='Public'
  AND np.income_band='$0-$30,000'
  AND np.net_price<=30000
ORDER BY np.net_price, iy.completion_rate DESC
LIMIT 25;
```

### Open MongoDB

```powershell
docker compose exec mongo mongosh -u college_admin -p college_mongo_password --authenticationDatabase admin college_explorer
```

```javascript
db.college_profiles.countDocuments({})
db.college_profiles.findOne({}, {name:1, state:1, annual_metrics:{$slice:-1}, programs:{$slice:3}})
```

## 23. Honest differences between proposal and current implementation

An instructor may compare Phase I promises with Phase II evidence. Be prepared:

| Proposal expectation | Current implementation | How to explain it |
|---|---|---|
| Bulk historical files plus API development workflow | Reproducible official API snapshot | The API snapshot delivered a reliable Phase II system with eight historical years; bulk loading remains a final-report expansion |
| Approximately 200-500 MongoDB profiles | 50 profiles | Reduced controlled demo scope; document-model comparison still works, but this is a stated limitation and expansion target |
| Multiple experiments F1-F3 | Automated F1 plus SQL scripts for F2/F3 | F1 is the required fully controlled demo experiment; F2/F3 provide additional depth if measured before the demo |
| Preserve detailed suppression reasons | API null plus combined reason | API collapses some reasons; bulk CSV is needed to retain exact PS versus NA distinctions |

Never hide these differences. Explain the implemented choice, demonstrate working evidence, and identify the improvement.

## 24. Demo failure backup plan

- Start Docker Desktop at least 20 minutes before class.
- Run `docker compose up -d` and `docker compose ps`.
- Validate all services and query tabs.
- Keep `q1_results.json` and copied plan text available offline.
- Save screenshots of the ER diagram, validation output, plans, and MongoDB document.
- Do not download API data during the live demo.
- If Streamlit fails, demonstrate queries using the MySQL shell.
- If an experiment takes too long, show the already saved controlled results and explain exactly how they were produced.
- Keep a copy of the project ZIP and raw snapshot on local storage and Google Drive.


