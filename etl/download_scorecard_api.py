from __future__ import annotations

import argparse
import hashlib
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

API_URL = "https://api.data.gov/ed/collegescorecard/v1/schools.json"
DEFAULT_YEARS = tuple(range(2017, 2025))
BASE_FIELDS = (
    "id",
    "ope6_id",
    "school.name",
    "school.city",
    "school.state",
    "school.ownership",
    "school.degrees_awarded.predominant",
    "school.main_campus",
    "location.lat",
    "location.lon",
    "latest.programs.cip_4_digit.code",
    "latest.programs.cip_4_digit.title",
    "latest.programs.cip_4_digit.ope6_id",
    "latest.programs.cip_4_digit.credential.level",
    "latest.programs.cip_4_digit.credential.title",
    "latest.programs.cip_4_digit.counts.ipeds_awards1",
    "latest.programs.cip_4_digit.counts.ipeds_awards2",
    "latest.programs.cip_4_digit.earnings.1_yr.overall_median_earnings",
    "latest.programs.cip_4_digit.debt.staff_grad_plus.all.eval_inst.median",
    "latest.programs.cip_4_digit.debt.staff_grad_plus.all.all_inst.median",
)
YEAR_SUFFIXES = (
    "student.size",
    "aid.pell_grant_rate",
    "admissions.admission_rate.overall",
    "completion.completion_rate_4yr_150nt",
    "cost.net_price.public.by_income_level.0-30000",
    "cost.net_price.public.by_income_level.30001-48000",
    "cost.net_price.public.by_income_level.48001-75000",
    "cost.net_price.public.by_income_level.75001-110000",
    "cost.net_price.public.by_income_level.110001-plus",
    "cost.net_price.private.by_income_level.0-30000",
    "cost.net_price.private.by_income_level.30001-48000",
    "cost.net_price.private.by_income_level.48001-75000",
    "cost.net_price.private.by_income_level.75001-110000",
    "cost.net_price.private.by_income_level.110001-plus",
)


def requested_fields(years: tuple[int, ...]) -> str:
    return ",".join((*BASE_FIELDS, *(f"{year}.{suffix}" for year in years for suffix in YEAR_SUFFIXES)))


def get_page(
    api_key: str,
    state: str,
    page: int,
    per_page: int,
    years: tuple[int, ...],
) -> dict[str, Any]:
    params = {
        "api_key": api_key,
        "school.state": state,
        "school.degrees_awarded.predominant": 3,
        "_page": page,
        "_per_page": per_page,
        "all_programs_nested": "true",
        "fields": requested_fields(years),
    }
    url = API_URL + "?" + urllib.parse.urlencode(params)
    for attempt in range(5):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "DSCI551-College-Explorer/1.0"})
            with urllib.request.urlopen(request, timeout=120) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            if exc.code != 429:
                raise
            time.sleep(2 ** attempt)
    raise RuntimeError("College Scorecard API rate limit persisted after five retries")


def download(
    api_key: str,
    states: tuple[str, ...],
    pages_per_state: int,
    per_page: int,
    years: tuple[int, ...],
) -> dict[str, Any]:
    records: list[dict[str, Any]] = []
    requests_log: list[dict[str, Any]] = []
    for state in states:
        for page in range(pages_per_state):
            payload = get_page(api_key, state, page, per_page, years)
            page_records = payload.get("results", [])
            records.extend(page_records)
            requests_log.append(
                {
                    "state": state,
                    "page": page,
                    "returned": len(page_records),
                    "available": payload.get("metadata", {}).get("total"),
                }
            )
            if len(page_records) < per_page:
                break
    return {
        "source": "U.S. Department of Education College Scorecard API",
        "source_url": API_URL,
        "downloaded_at_utc": datetime.now(timezone.utc).isoformat(),
        "release_label": "API snapshot - institution years 2017-2024 and latest programs",
        "states": list(states),
        "years": list(years),
        "requests": requests_log,
        "records": records,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Download a reproducible College Scorecard sample")
    parser.add_argument("--output", default="data/raw/scorecard_sample.json")
    parser.add_argument("--states", nargs="+", default=["CA", "TX"])
    parser.add_argument("--pages-per-state", type=int, default=1)
    parser.add_argument("--per-page", type=int, default=50)
    parser.add_argument("--years", nargs="+", type=int, default=list(DEFAULT_YEARS))
    parser.add_argument("--api-key", default=os.getenv("SCORECARD_API_KEY", "DEMO_KEY"))
    args = parser.parse_args()

    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    payload = download(
        args.api_key,
        tuple(state.upper() for state in args.states),
        args.pages_per_state,
        args.per_page,
        tuple(args.years),
    )
    encoded = json.dumps(payload, indent=2, sort_keys=True).encode("utf-8")
    output.write_bytes(encoded)
    print(f"Wrote {len(payload['records'])} institutions to {output}")
    print(f"SHA-256: {hashlib.sha256(encoded).hexdigest()}")


if __name__ == "__main__":
    main()

