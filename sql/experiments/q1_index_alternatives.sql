USE college_explorer;

-- Run one alternative at a time. Capture EXPLAIN ANALYZE and seven timings.
-- Baseline retains only the primary/foreign-key indexes from 00_schema.sql.

-- Alternative A: equality columns, then range column (recommended for Q1).
CREATE INDEX idx_q1_band_year_price
    ON net_prices (income_band, data_year, net_price, unitid);

EXPLAIN ANALYZE
SELECT i.institution_name, np.net_price, iy.completion_rate
FROM institutions i
JOIN institution_years iy ON iy.unitid = i.unitid
JOIN net_prices np ON np.unitid = iy.unitid AND np.data_year = iy.data_year
WHERE i.state = 'CA'
  AND iy.data_year = 2024
  AND np.income_band = '$0-$30,000'
  AND np.net_price <= 20000
ORDER BY np.net_price, iy.completion_rate DESC
LIMIT 25;

DROP INDEX idx_q1_band_year_price ON net_prices;

-- Alternative B: range before the income band; compare rows examined and sorting.
CREATE INDEX idx_q1_year_price_band
    ON net_prices (data_year, net_price, income_band, unitid);

-- Re-run the same EXPLAIN ANALYZE above, then vary budget 10000 vs 60000.
DROP INDEX idx_q1_year_price_band ON net_prices;

