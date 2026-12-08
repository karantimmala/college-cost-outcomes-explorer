from __future__ import annotations


Q1_AFFORDABLE_COLLEGES = """
SELECT
    i.unitid,
    i.institution_name,
    i.city,
    i.state,
    iy.data_year,
    iy.control_name,
    iy.student_size,
    ROUND(iy.completion_rate * 100, 1) AS completion_rate_pct,
    np.income_band,
    np.net_price
FROM institutions AS i
JOIN institution_years AS iy
  ON iy.unitid = i.unitid
JOIN net_prices AS np
  ON np.unitid = iy.unitid AND np.data_year = iy.data_year
WHERE i.state = %s
  AND iy.data_year = %s
  AND iy.control_name = %s
  AND np.income_band = %s
  AND np.net_price IS NOT NULL
  AND np.net_price <= %s
ORDER BY np.net_price ASC, iy.completion_rate DESC, i.institution_name ASC
LIMIT %s
"""


Q2_PRICE_BANDS = """
SELECT
    i.institution_name,
    np.data_year,
    np.income_band,
    np.net_price,
    np.missingness_code
FROM institutions AS i
JOIN net_prices AS np ON np.unitid = i.unitid
WHERE i.unitid = %s AND np.data_year = %s
ORDER BY np.band_order
"""


Q3_HISTORY = """
SELECT
    i.unitid,
    i.institution_name,
    iy.data_year,
    iy.student_size,
    ROUND(iy.pell_share * 100, 1) AS pell_share_pct,
    ROUND(iy.admission_rate * 100, 1) AS admission_rate_pct,
    ROUND(iy.completion_rate * 100, 1) AS completion_rate_pct,
    np.net_price,
    np.missingness_code
FROM institutions AS i
JOIN institution_years AS iy ON iy.unitid = i.unitid
LEFT JOIN net_prices AS np
  ON np.unitid = iy.unitid
 AND np.data_year = iy.data_year
 AND np.income_band = %s
WHERE i.unitid = %s
ORDER BY iy.data_year
"""


Q4_PROGRAM_SEARCH = """
SELECT DISTINCT
    i.unitid,
    i.institution_name,
    i.state,
    f.cip4,
    f.cip_description,
    f.credential_name,
    io.completers_count,
    po.median_debt,
    po.median_earnings,
    po.outcome_year,
    po.missingness_code
FROM fields_of_study AS f
JOIN institution_offerings AS io
  ON io.cip4 = f.cip4 AND io.credential_level = f.credential_level
JOIN institutions AS i ON i.unitid = io.unitid
LEFT JOIN program_outcomes AS po
  ON po.opeid6 = i.opeid6
 AND po.cip4 = io.cip4
 AND po.credential_level = io.credential_level
WHERE (f.cip4 = %s OR LOWER(f.cip_description) LIKE %s)
  AND (%s = 0 OR f.credential_level = %s)
  AND (%s = 'ALL' OR i.state = %s)
ORDER BY po.median_earnings DESC, i.institution_name ASC
LIMIT %s
"""


Q5_MISSINGNESS = """
SELECT
    i.state,
    np.data_year,
    np.income_band,
    COUNT(*) AS total_price_rows,
    SUM(np.net_price IS NULL) AS unavailable_rows,
    ROUND(100.0 * SUM(np.net_price IS NULL) / COUNT(*), 2) AS unavailable_pct
FROM net_prices AS np
JOIN institutions AS i ON i.unitid = np.unitid
WHERE np.data_year = %s
GROUP BY i.state, np.data_year, np.income_band, np.band_order
ORDER BY i.state, np.band_order
"""


Q6_BALANCED_MATCH = """
SELECT
    i.unitid,
    i.institution_name,
    i.city,
    i.state,
    iy.control_name,
    np.net_price,
    ROUND(iy.completion_rate * 100, 1) AS completion_rate_pct,
    iy.student_size
FROM institutions AS i
JOIN institution_years AS iy ON iy.unitid = i.unitid
JOIN net_prices AS np
  ON np.unitid = iy.unitid AND np.data_year = iy.data_year
WHERE i.state = %s
  AND iy.data_year = %s
  AND np.income_band = %s
  AND np.net_price <= %s
  AND iy.completion_rate >= %s
ORDER BY iy.completion_rate DESC, np.net_price ASC
LIMIT %s
"""


LOOKUPS = {
    "states": "SELECT DISTINCT state FROM institutions ORDER BY state",
    "years": "SELECT DISTINCT data_year FROM institution_years ORDER BY data_year DESC",
    "controls": "SELECT DISTINCT control_name FROM institution_years ORDER BY control_name",
    "income_bands": "SELECT DISTINCT income_band, band_order FROM net_prices ORDER BY band_order",
    "institutions": "SELECT unitid, institution_name, state FROM institutions ORDER BY institution_name",
    "credentials": "SELECT DISTINCT credential_level, credential_name FROM fields_of_study ORDER BY credential_level",
}

