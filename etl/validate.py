from __future__ import annotations

from college_explorer.db import query_dataframe, query_scalar


CHECKS = {
    "institutions": "SELECT COUNT(*) FROM institutions",
    "institution_years": "SELECT COUNT(*) FROM institution_years",
    "net_prices": "SELECT COUNT(*) FROM net_prices",
    "fields_of_study": "SELECT COUNT(*) FROM fields_of_study",
    "institution_offerings": "SELECT COUNT(*) FROM institution_offerings",
    "program_outcomes": "SELECT COUNT(*) FROM program_outcomes",
    "orphan_years": """SELECT COUNT(*) FROM institution_years iy
                        LEFT JOIN institutions i ON i.unitid=iy.unitid
                        WHERE i.unitid IS NULL""",
    "orphan_prices": """SELECT COUNT(*) FROM net_prices np
                         LEFT JOIN institution_years iy
                           ON iy.unitid=np.unitid AND iy.data_year=np.data_year
                         WHERE iy.unitid IS NULL""",
    "invalid_rates": """SELECT COUNT(*) FROM institution_years
                         WHERE pell_share NOT BETWEEN 0 AND 1
                            OR admission_rate NOT BETWEEN 0 AND 1
                            OR completion_rate NOT BETWEEN 0 AND 1""",
    "negative_amounts": """SELECT
                           (SELECT COUNT(*) FROM net_prices WHERE net_price < 0) +
                           (SELECT COUNT(*) FROM program_outcomes
                            WHERE median_debt < 0 OR median_earnings < 0)""",
}


def main() -> None:
    print("Validation report")
    print("=" * 60)
    results = {name: query_scalar(sql) for name, sql in CHECKS.items()}
    for name, value in results.items():
        print(f"{name:24s} {value}")
    batches = query_dataframe(
        "SELECT batch_id, release_label, status, accepted_rows, rejected_rows, completed_at "
        "FROM import_batches ORDER BY batch_id DESC"
    )
    print("\nImport batches")
    print(batches.to_string(index=False))
    failures = [name for name in ("orphan_years", "orphan_prices", "invalid_rates", "negative_amounts") if results[name]]
    if failures:
        raise SystemExit(f"FAILED checks: {', '.join(failures)}")
    print("\nPASS: integrity, rate-range, and nonnegative-amount checks succeeded.")


if __name__ == "__main__":
    main()

