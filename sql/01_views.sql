USE college_explorer;

CREATE OR REPLACE VIEW v_college_year_price AS
SELECT
    i.unitid,
    i.opeid6,
    i.institution_name,
    i.city,
    i.state,
    iy.data_year,
    iy.control_name,
    iy.student_size,
    iy.pell_share,
    iy.admission_rate,
    iy.completion_rate,
    np.income_band,
    np.band_order,
    np.net_price,
    np.missingness_code
FROM institutions i
JOIN institution_years iy ON iy.unitid = i.unitid
JOIN net_prices np ON np.unitid = iy.unitid AND np.data_year = iy.data_year;

CREATE OR REPLACE VIEW v_program_search AS
SELECT DISTINCT
    i.unitid,
    i.institution_name,
    i.state,
    f.cip4,
    f.cip_description,
    f.credential_level,
    f.credential_name,
    io.completers_count,
    po.median_debt,
    po.median_earnings,
    po.outcome_year,
    po.missingness_code
FROM institutions i
JOIN institution_offerings io ON io.unitid = i.unitid
JOIN fields_of_study f
  ON f.cip4 = io.cip4 AND f.credential_level = io.credential_level
LEFT JOIN program_outcomes po
  ON po.opeid6 = i.opeid6
 AND po.cip4 = io.cip4
 AND po.credential_level = io.credential_level;

