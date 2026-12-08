USE college_explorer;

EXPLAIN ANALYZE
SELECT DISTINCT i.institution_name, f.cip_description,
       f.credential_name, po.median_debt, po.median_earnings
FROM fields_of_study f
JOIN institution_offerings io
  ON io.cip4 = f.cip4 AND io.credential_level = f.credential_level
JOIN institutions i ON i.unitid = io.unitid
LEFT JOIN program_outcomes po
  ON po.opeid6 = i.opeid6
 AND po.cip4 = io.cip4
 AND po.credential_level = io.credential_level
WHERE f.cip4 = '1101' AND f.credential_level = 3
ORDER BY po.median_earnings DESC;

-- The field-led index is idx_offering_field.
-- For a comparison, temporarily drop it, repeat the plan/timings, and recreate it:
-- DROP INDEX idx_offering_field ON institution_offerings;
-- CREATE INDEX idx_offering_field
--   ON institution_offerings (cip4, credential_level, unitid);

