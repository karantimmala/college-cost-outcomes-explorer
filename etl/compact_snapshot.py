"""Compact a full nested API response to only the fields used by this project.

This utility is mostly for maintainers. The regular downloader already requests this
compact field set; it also lets an older broad API response be repaired without a
second network request.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


def compact_program(program: dict[str, Any]) -> dict[str, Any]:
    credential = program.get("credential") or {}
    counts = program.get("counts") or {}
    earnings = program.get("earnings") or {}
    one_year = earnings.get("1_yr") or {}
    debt = program.get("debt") or {}
    staff = debt.get("staff_grad_plus") or {}
    all_debt = staff.get("all") or {}
    return {
        "code": program.get("code"),
        "title": program.get("title"),
        "ope6_id": program.get("ope6_id"),
        "credential": {"level": credential.get("level"), "title": credential.get("title")},
        "counts": {"ipeds_awards1": counts.get("ipeds_awards1"), "ipeds_awards2": counts.get("ipeds_awards2")},
        "earnings": {"1_yr": {"overall_median_earnings": one_year.get("overall_median_earnings")}},
        "debt": {
            "staff_grad_plus": {
                "all": {
                    "eval_inst": {"median": (all_debt.get("eval_inst") or {}).get("median")},
                    "all_inst": {"median": (all_debt.get("all_inst") or {}).get("median")},
                }
            }
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("source")
    parser.add_argument("destination")
    args = parser.parse_args()
    source = Path(args.source)
    destination = Path(args.destination)
    payload = json.loads(source.read_text(encoding="utf-8"))
    for record in payload.get("records", []):
        for key in list(record):
            if key.endswith(".programs.cip_4_digit") and key != "latest.programs.cip_4_digit":
                del record[key]
        record["latest.programs.cip_4_digit"] = [
            compact_program(program) for program in record.get("latest.programs.cip_4_digit") or []
        ]
    destination.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
    print(f"Compacted {len(payload.get('records', []))} institution profiles to {destination}")


if __name__ == "__main__":
    main()

