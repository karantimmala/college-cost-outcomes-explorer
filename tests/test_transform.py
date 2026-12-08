from etl.transform import decimal_or_none, normalize_cip, normalize_opeid, transform


def test_cleaning_helpers_preserve_missingness_and_leading_zeroes():
    assert decimal_or_none("PS") is None
    assert decimal_or_none("NA") is None
    assert decimal_or_none("123.45") is not None
    assert normalize_cip("11.01") == "1101"
    assert normalize_opeid("1234") == "001234"


def test_transform_creates_natural_grain_without_program_duplication():
    record = {
        "id": 123456,
        "ope6_id": "001234",
        "school.name": "Example College",
        "school.city": "Example",
        "school.state": "CA",
        "school.ownership": 1,
        "school.degrees_awarded.predominant": 3,
        "2024.student.size": 1000,
        "2024.completion.completion_rate_4yr_150nt": 0.75,
        "2024.cost.net_price.public.by_income_level.0-30000": 9000,
        "2024.cost.net_price.public.by_income_level.30001-48000": -250,
        "latest.programs.cip_4_digit": [
            {
                "code": "1101",
                "title": "Computer and Information Sciences, General.",
                "ope6_id": "001234",
                "credential": {"level": 3, "title": "Bachelor's Degree"},
                "counts": {"ipeds_awards1": 10, "ipeds_awards2": 12},
                "earnings": {"1_yr": {"overall_median_earnings": 65000}},
                "debt": {"staff_grad_plus": {"all": {"eval_inst": {"median": 18000}}}},
            }
        ],
    }
    rows = transform({"years": [2024], "records": [record, record]}, batch_id=1)
    assert len(rows.institutions) == 1
    assert len(rows.institution_years) == 1
    assert len(rows.net_prices) == 5
    assert len(rows.institution_offerings) == 1
    assert len(rows.program_outcomes) == 1
    assert next(iter(rows.net_prices.values()))[7] == "REPORTED"
    rejected_price = rows.net_prices[("123456", 2024, "$30,001-$48,000")]
    assert rejected_price[4] is None
    assert rejected_price[7] == "NEGATIVE_SOURCE_VALUE_REJECTED"

