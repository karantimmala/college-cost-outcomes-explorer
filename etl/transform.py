from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any


CONTROL_NAMES = {1: "Public", 2: "Private nonprofit", 3: "Private for-profit"}
INCOME_BANDS = (
    ("$0-$30,000", "0-30000"),
    ("$30,001-$48,000", "30001-48000"),
    ("$48,001-$75,000", "48001-75000"),
    ("$75,001-$110,000", "75001-110000"),
    ("$110,001+", "110001-plus"),
)


@dataclass
class NormalizedRows:
    program_groups: dict[str, tuple[Any, ...]] = field(default_factory=dict)
    institutions: dict[str, tuple[Any, ...]] = field(default_factory=dict)
    institution_years: dict[tuple[str, int], tuple[Any, ...]] = field(default_factory=dict)
    net_prices: dict[tuple[str, int, str], tuple[Any, ...]] = field(default_factory=dict)
    fields_of_study: dict[tuple[str, int], tuple[Any, ...]] = field(default_factory=dict)
    institution_offerings: dict[tuple[str, str, int], tuple[Any, ...]] = field(default_factory=dict)
    program_outcomes: dict[tuple[str, str, int, str], tuple[Any, ...]] = field(default_factory=dict)
    rejected: list[str] = field(default_factory=list)


def decimal_or_none(value: Any) -> Decimal | None:
    if value in (None, "", "NA", "PS", "PrivacySuppressed"):
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return None


def int_or_none(value: Any) -> int | None:
    if value in (None, "", "NA", "PS", "PrivacySuppressed"):
        return None
    try:
        return int(float(value))
    except (ValueError, TypeError):
        return None


def first_not_none(*values: Any) -> Any:
    return next((value for value in values if value is not None), None)


def missingness(*values: Any) -> str:
    return "REPORTED" if any(value is not None for value in values) else "UNAVAILABLE_OR_SUPPRESSED"


def nonnegative_amount_with_reason(value: Any) -> tuple[Decimal | None, str]:
    """Keep source anomalies auditable without loading an invalid analytical amount."""
    parsed = decimal_or_none(value)
    if parsed is None:
        return None, "UNAVAILABLE_OR_SUPPRESSED"
    if parsed < 0:
        return None, "NEGATIVE_SOURCE_VALUE_REJECTED"
    return parsed, "REPORTED"


def normalize_cip(value: Any) -> str:
    text = str(value or "").replace(".", "").strip()
    return text.zfill(4)[:4]


def normalize_opeid(value: Any) -> str:
    return str(value or "").split(".")[0].zfill(6)[:6]


def transform(payload: dict[str, Any], batch_id: int) -> NormalizedRows:
    rows = NormalizedRows()
    years = tuple(int(year) for year in payload.get("years", range(2017, 2025)))

    for source in payload.get("records", []):
        unitid = str(source.get("id") or "").strip()
        opeid6 = normalize_opeid(source.get("ope6_id"))
        name = str(source.get("school.name") or "").strip()
        state = str(source.get("school.state") or "").strip().upper()
        if not unitid or not opeid6 or not name or len(state) != 2:
            rows.rejected.append(f"Missing key identity fields for source id={source.get('id')!r}")
            continue

        control = int_or_none(source.get("school.ownership")) or 0
        group_name = name
        rows.program_groups.setdefault(opeid6, (opeid6, group_name))
        rows.institutions[unitid] = (
            unitid,
            opeid6,
            name,
            source.get("school.city"),
            state,
            decimal_or_none(source.get("location.lat")),
            decimal_or_none(source.get("location.lon")),
            source.get("school.main_campus"),
        )

        for year in years:
            prefix = f"{year}."
            student_size = int_or_none(source.get(prefix + "student.size"))
            pell_share = decimal_or_none(source.get(prefix + "aid.pell_grant_rate"))
            admission_rate = decimal_or_none(source.get(prefix + "admissions.admission_rate.overall"))
            completion_rate = decimal_or_none(source.get(prefix + "completion.completion_rate_4yr_150nt"))
            pred_degree = int_or_none(source.get("school.degrees_awarded.predominant"))
            has_price = any(
                source.get(prefix + f"cost.net_price.{basis}.by_income_level.{suffix}") is not None
                for basis in ("public", "private")
                for _, suffix in INCOME_BANDS
            )
            if not any(value is not None for value in (student_size, pell_share, admission_rate, completion_rate)) and not has_price:
                continue

            rows.institution_years[(unitid, year)] = (
                unitid,
                year,
                control,
                CONTROL_NAMES.get(control, "Unknown"),
                pred_degree,
                student_size,
                pell_share,
                admission_rate,
                completion_rate,
                batch_id,
            )
            basis = "public" if control == 1 else "private"
            for band_order, (band_label, suffix) in enumerate(INCOME_BANDS, start=1):
                metric = f"{prefix}cost.net_price.{basis}.by_income_level.{suffix}"
                value, value_status = nonnegative_amount_with_reason(source.get(metric))
                rows.net_prices[(unitid, year, band_label)] = (
                    unitid,
                    year,
                    band_label,
                    band_order,
                    value,
                    basis.upper(),
                    metric,
                    value_status,
                )

        programs = source.get("latest.programs.cip_4_digit") or []
        for program in programs:
            cip4 = normalize_cip(program.get("code"))
            credential = program.get("credential") or {}
            credential_level = int_or_none(credential.get("level"))
            if len(cip4) != 4 or credential_level is None:
                continue
            program_opeid = normalize_opeid(program.get("ope6_id")) or opeid6
            rows.program_groups.setdefault(program_opeid, (program_opeid, group_name))
            field_key = (cip4, credential_level)
            rows.fields_of_study[field_key] = (
                cip4,
                credential_level,
                program.get("title") or f"CIP {cip4}",
                credential.get("title") or f"Credential level {credential_level}",
            )
            counts = program.get("counts") or {}
            count_values = [int_or_none(counts.get("ipeds_awards1")), int_or_none(counts.get("ipeds_awards2"))]
            non_null_counts = [value for value in count_values if value is not None]
            completers = sum(non_null_counts) if non_null_counts else None
            rows.institution_offerings[(unitid, cip4, credential_level)] = (
                unitid,
                cip4,
                credential_level,
                completers,
            )
            earnings = decimal_or_none(
                (((program.get("earnings") or {}).get("1_yr") or {}).get("overall_median_earnings"))
            )
            staff_debt = (((program.get("debt") or {}).get("staff_grad_plus") or {}).get("all") or {})
            debt = first_not_none(
                decimal_or_none((staff_debt.get("eval_inst") or {}).get("median")),
                decimal_or_none((staff_debt.get("all_inst") or {}).get("median")),
            )
            cohort = "latest-api-pooled-cohort"
            outcome_year = max(years)
            outcome_key = (program_opeid, cip4, credential_level, cohort)
            candidate = (
                program_opeid,
                cip4,
                credential_level,
                cohort,
                outcome_year,
                debt,
                earnings,
                missingness(debt, earnings),
            )
            existing = rows.program_outcomes.get(outcome_key)
            if existing is None or (existing[5] is None and existing[6] is None):
                rows.program_outcomes[outcome_key] = candidate

    return rows

