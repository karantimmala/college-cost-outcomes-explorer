USE college_explorer;

-- The primary key (unitid, data_year) supports one institution's ordered history.
EXPLAIN ANALYZE
SELECT iy.data_year, iy.completion_rate, np.net_price
FROM institution_years iy
LEFT JOIN net_prices np
  ON np.unitid = iy.unitid
 AND np.data_year = iy.data_year
 AND np.income_band = '$30,001-$48,000'
WHERE iy.unitid = '110635'
ORDER BY iy.data_year;

-- Compare with this broad aggregation, which reads many institution-year rows.
EXPLAIN ANALYZE
SELECT data_year, AVG(completion_rate)
FROM institution_years
GROUP BY data_year
ORDER BY data_year;

