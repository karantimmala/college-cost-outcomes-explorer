from __future__ import annotations

import argparse
import hashlib
import json
import time
from pathlib import Path
from typing import Any, Iterable

import mysql.connector
from pymongo import MongoClient, ReplaceOne

from college_explorer.config import SETTINGS
from etl.transform import NormalizedRows, transform


def connect_mysql(max_attempts: int = 30):
    for attempt in range(max_attempts):
        try:
            return mysql.connector.connect(
                host=SETTINGS.mysql_host,
                port=SETTINGS.mysql_port,
                database=SETTINGS.mysql_database,
                user=SETTINGS.mysql_user,
                password=SETTINGS.mysql_password,
                autocommit=False,
            )
        except mysql.connector.Error:
            if attempt == max_attempts - 1:
                raise
            time.sleep(2)


def insert_many(cursor, sql: str, values: Iterable[tuple[Any, ...]]) -> int:
    materialized = list(values)
    if materialized:
        cursor.executemany(sql, materialized)
    return len(materialized)


def load_mysql(payload: dict[str, Any], source_path: Path, source_hash: str) -> tuple[int, NormalizedRows]:
    connection = connect_mysql()
    cursor = connection.cursor()
    try:
        cursor.execute(
            """
            INSERT INTO import_batches
                (source_name, source_url, release_label, source_sha256, status)
            VALUES (%s, %s, %s, %s, 'STARTED')
            ON DUPLICATE KEY UPDATE
                batch_id = LAST_INSERT_ID(batch_id),
                started_at = CURRENT_TIMESTAMP,
                completed_at = NULL,
                status = 'STARTED',
                accepted_rows = 0,
                rejected_rows = 0,
                notes = NULL
            """,
            (
                payload.get("source", "College Scorecard"),
                payload.get("source_url"),
                payload.get("release_label", source_path.name),
                source_hash,
            ),
        )
        batch_id = cursor.lastrowid
        rows = transform(payload, batch_id)

        # Re-running the same snapshot is idempotent. Child rows are replaced after parents.
        insert_many(
            cursor,
            "INSERT INTO program_groups (opeid6, group_name) VALUES (%s,%s) "
            "ON DUPLICATE KEY UPDATE group_name=VALUES(group_name)",
            rows.program_groups.values(),
        )
        insert_many(
            cursor,
            """INSERT INTO institutions
               (unitid, opeid6, institution_name, city, state, latitude, longitude, main_campus)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
               ON DUPLICATE KEY UPDATE opeid6=VALUES(opeid6), institution_name=VALUES(institution_name),
                 city=VALUES(city), state=VALUES(state), latitude=VALUES(latitude),
                 longitude=VALUES(longitude), main_campus=VALUES(main_campus)""",
            rows.institutions.values(),
        )
        insert_many(
            cursor,
            """INSERT INTO institution_years
               (unitid, data_year, control_code, control_name, predominant_degree_code,
                student_size, pell_share, admission_rate, completion_rate, import_batch_id)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
               ON DUPLICATE KEY UPDATE control_code=VALUES(control_code), control_name=VALUES(control_name),
                 predominant_degree_code=VALUES(predominant_degree_code), student_size=VALUES(student_size),
                 pell_share=VALUES(pell_share), admission_rate=VALUES(admission_rate),
                 completion_rate=VALUES(completion_rate), import_batch_id=VALUES(import_batch_id)""",
            rows.institution_years.values(),
        )
        insert_many(
            cursor,
            """INSERT INTO net_prices
               (unitid, data_year, income_band, band_order, net_price, price_basis,
                source_metric_code, missingness_code)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
               ON DUPLICATE KEY UPDATE band_order=VALUES(band_order), net_price=VALUES(net_price),
                 price_basis=VALUES(price_basis), source_metric_code=VALUES(source_metric_code),
                 missingness_code=VALUES(missingness_code)""",
            rows.net_prices.values(),
        )
        insert_many(
            cursor,
            """INSERT INTO fields_of_study
               (cip4, credential_level, cip_description, credential_name)
               VALUES (%s,%s,%s,%s)
               ON DUPLICATE KEY UPDATE cip_description=VALUES(cip_description),
                 credential_name=VALUES(credential_name)""",
            rows.fields_of_study.values(),
        )
        insert_many(
            cursor,
            """INSERT INTO institution_offerings
               (unitid, cip4, credential_level, completers_count)
               VALUES (%s,%s,%s,%s)
               ON DUPLICATE KEY UPDATE completers_count=VALUES(completers_count)""",
            rows.institution_offerings.values(),
        )
        insert_many(
            cursor,
            """INSERT INTO program_outcomes
               (opeid6, cip4, credential_level, cohort, outcome_year,
                median_debt, median_earnings, missingness_code)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
               ON DUPLICATE KEY UPDATE outcome_year=VALUES(outcome_year),
                 median_debt=VALUES(median_debt), median_earnings=VALUES(median_earnings),
                 missingness_code=VALUES(missingness_code)""",
            rows.program_outcomes.values(),
        )

        accepted = sum(
            len(collection)
            for collection in (
                rows.institutions,
                rows.institution_years,
                rows.net_prices,
                rows.institution_offerings,
                rows.program_outcomes,
            )
        )
        cursor.execute(
            """UPDATE import_batches
               SET completed_at=CURRENT_TIMESTAMP, status='COMPLETED',
                   accepted_rows=%s, rejected_rows=%s, notes=%s
               WHERE batch_id=%s""",
            (accepted, len(rows.rejected), f"Loaded from {source_path.name}", batch_id),
        )
        connection.commit()
        return batch_id, rows
    except Exception as exc:
        connection.rollback()
        raise RuntimeError(f"MySQL load failed and was rolled back: {exc}") from exc
    finally:
        cursor.close()
        connection.close()


def build_profiles(payload: dict[str, Any]) -> list[dict[str, Any]]:
    profiles: list[dict[str, Any]] = []
    years = [int(value) for value in payload.get("years", range(2017, 2025))]
    for source in payload.get("records", []):
        control = source.get("school.ownership")
        basis = "public" if control == 1 else "private"
        annual = []
        for year in years:
            prefix = f"{year}."
            prices = {}
            for document_key, suffix in (
                ("income_0_30000", "0-30000"),
                ("income_30001_48000", "30001-48000"),
                ("income_48001_75000", "48001-75000"),
                ("income_75001_110000", "75001-110000"),
                ("income_110001_plus", "110001-plus"),
            ):
                prices[document_key] = source.get(prefix + f"cost.net_price.{basis}.by_income_level.{suffix}")
            annual.append(
                {
                    "year": year,
                    "student_size": source.get(prefix + "student.size"),
                    "pell_share": source.get(prefix + "aid.pell_grant_rate"),
                    "admission_rate": source.get(prefix + "admissions.admission_rate.overall"),
                    "completion_rate": source.get(prefix + "completion.completion_rate_4yr_150nt"),
                    "net_prices": prices,
                }
            )
        programs = []
        for program in source.get("latest.programs.cip_4_digit") or []:
            credential = program.get("credential") or {}
            earnings = (((program.get("earnings") or {}).get("1_yr") or {}).get("overall_median_earnings"))
            staff_debt = (((program.get("debt") or {}).get("staff_grad_plus") or {}).get("all") or {})
            debt = (staff_debt.get("eval_inst") or {}).get("median")
            if debt is None:
                debt = (staff_debt.get("all_inst") or {}).get("median")
            programs.append(
                {
                    "cip4": str(program.get("code") or "").replace(".", "").zfill(4)[:4],
                    "title": program.get("title"),
                    "credential_level": credential.get("level"),
                    "credential_name": credential.get("title"),
                    "median_earnings": earnings,
                    "median_debt": debt,
                }
            )
        profiles.append(
            {
                "_id": str(source.get("id")),
                "opeid6": str(source.get("ope6_id") or "").zfill(6)[:6],
                "name": source.get("school.name"),
                "city": source.get("school.city"),
                "state": source.get("school.state"),
                "control_code": control,
                "annual_metrics": annual,
                "programs": programs,
            }
        )
    return profiles


def load_mongo(payload: dict[str, Any]) -> int:
    client = MongoClient(
        host=SETTINGS.mongo_host,
        port=SETTINGS.mongo_port,
        username=SETTINGS.mongo_user,
        password=SETTINGS.mongo_password,
        authSource="admin",
    )
    try:
        collection = client[SETTINGS.mongo_database]["college_profiles"]
        profiles = build_profiles(payload)
        if profiles:
            collection.bulk_write(
                [ReplaceOne({"_id": profile["_id"]}, profile, upsert=True) for profile in profiles],
                ordered=False,
            )
        collection.create_index([("state", 1), ("annual_metrics.net_prices.income_0_30000", 1)])
        collection.create_index([("programs.cip4", 1), ("programs.credential_level", 1)])
        return len(profiles)
    finally:
        client.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Load the same Scorecard snapshot into MySQL and MongoDB")
    parser.add_argument("--source", default="data/raw/scorecard_sample.json")
    args = parser.parse_args()
    source_path = Path(args.source)
    raw = source_path.read_bytes()
    payload = json.loads(raw)
    source_hash = hashlib.sha256(raw).hexdigest()
    batch_id, rows = load_mysql(payload, source_path, source_hash)
    mongo_count = load_mongo(payload)
    print(
        f"Batch {batch_id} complete: {len(rows.institutions)} institutions, "
        f"{len(rows.institution_years)} institution-years, {len(rows.net_prices)} prices, "
        f"{len(rows.institution_offerings)} offerings, {len(rows.program_outcomes)} outcomes, "
        f"{mongo_count} MongoDB profiles, {len(rows.rejected)} rejected source rows."
    )


if __name__ == "__main__":
    main()

