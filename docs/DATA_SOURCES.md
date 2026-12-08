# Data Sources and Field Mapping

## Official sources

- College Scorecard data page: <https://collegescorecard.ed.gov/data/>
- College Scorecard API: <https://api.data.gov/ed/collegescorecard/v1/schools.json>
- Institution technical documentation: <https://collegescorecard.ed.gov/files/InstitutionDataDocumentation.pdf>
- Field-of-study technical documentation: <https://collegescorecard.ed.gov/files/FieldOfStudyDataDocumentation.pdf>
- API key registration: <https://api.data.gov/signup/>

The included snapshot was downloaded from the official API and then compacted to remove unused nested fields. It contains 25 California and 25 Texas institutions. Its SHA-256 is:

```text
5D4BC57804CC62E350677858870C77F2D1ACEAC1E2BFA9F3D8193CD714804764
```

## Institution field mapping

| API field | Destination |
|---|---|
| `id` | `institutions.unitid` |
| `ope6_id` | `program_groups.opeid6`, `institutions.opeid6` |
| `school.name`, `.city`, `.state` | stable institution attributes |
| `school.ownership` | annual control code/name |
| `school.degrees_awarded.predominant` | annual predominant degree code |
| `{year}.student.size` | `institution_years.student_size` |
| `{year}.aid.pell_grant_rate` | `institution_years.pell_share` |
| `{year}.admissions.admission_rate.overall` | `institution_years.admission_rate` |
| `{year}.completion.completion_rate_4yr_150nt` | `institution_years.completion_rate` |
| `{year}.cost.net_price.{public/private}.by_income_level.{band}` | one `net_prices` row per band |

## Program field mapping

| Nested API field | Destination |
|---|---|
| `latest.programs.cip_4_digit.code` | `fields_of_study.cip4` |
| `.title` | `fields_of_study.cip_description` |
| `.credential.level`, `.credential.title` | field/credential key and label |
| `.counts.ipeds_awards1`, `.counts.ipeds_awards2` | summed `institution_offerings.completers_count` |
| `.earnings.1_yr.overall_median_earnings` | `program_outcomes.median_earnings` |
| `.debt.staff_grad_plus.all.eval_inst.median` | preferred `program_outcomes.median_debt` |
| `.debt.staff_grad_plus.all.all_inst.median` | debt fallback when evaluation-institution value is absent |

## Missing values

The downloadable bulk CSV can distinguish `PS` (privacy suppressed) from `NA` (not available). The API represents both as JSON `null`, so this API snapshot stores the reason as `UNAVAILABLE_OR_SUPPRESSED`. The raw null is retained, never replaced with zero, and Q5 reports its coverage.

The snapshot also contains four negative reported net-price anomalies. The untouched values remain in the raw JSON for auditability. During transformation they become SQL `NULL` with missingness code `NEGATIVE_SOURCE_VALUE_REJECTED`, because the analytical schema enforces a nonnegative net-price constraint. They are never converted to zero.

## Grain warning

UNITID identifies an institution branch. OPEID6 identifies a reporting group that may contain multiple branches. Field-of-study debt and earnings can be repeated in source records for branches sharing an OPEID6. The transformation de-duplicates these values into one `program_outcomes` key per OPEID6, CIP4, credential, and cohort.

