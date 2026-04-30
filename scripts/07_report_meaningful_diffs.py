#!/usr/bin/env python3
"""Phase-1 follow-up: emit a CSV of every (plan, rating_area, age) where the
Ideon-filed per-age price disagrees with the curve-model base price by more
than $0.10.

For each in-scope (plan_id, rating_area_id, age):
    ideon_price          = cdc_pricings.age_N
    base_price           = cdc_pricings.age_21 * age_curve[plan.state, age]
    abs_diff             = |ideon_price - base_price|

A row is emitted iff abs_diff > $0.10.

Filters mirror 02_build_denormalized.py / 05_audit_source_vs_curve.py:
  cdc_plans:   YEAR=2026, IS_ACTIVE=true, actively_marketed=true,
               length(id)=14, STATE not in (VT, NY), service_area_id present.
  cdc_pricings: YEAR=2026, IS_ACTIVE=true, plan_id in kept plans, age_21 > 0.

Output: data/derived/meaningful_diffs.csv
Columns: plan_id, rating_area_id, state, age, ideon_price, base_price,
         age_21, factor, diff, abs_diff
"""

from __future__ import annotations

import csv
import sys
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
DERIVED = ROOT / "data" / "derived"
DST = DERIVED / "meaningful_diffs.csv"

PLAN_YEAR = "2026"
EXCLUDED_STATES = {"VT", "NY"}
PLAN_ID_LEN = 14

THRESHOLD = Decimal("0.10")
ZERO = Decimal("0")
AGES = list(range(0, 65))

csv.field_size_limit(sys.maxsize)


def is_truthy(v: str) -> bool:
    return v.strip().lower() == "true"


def load_plan_states() -> dict[str, str]:
    out: dict[str, str] = {}
    src = RAW / "cdc_plans.csv"
    n_total = 0
    with src.open() as fh:
        for row in csv.DictReader(fh):
            n_total += 1
            if row["YEAR"] != PLAN_YEAR:
                continue
            if not is_truthy(row["IS_ACTIVE"]):
                continue
            if not is_truthy(row["actively_marketed"]):
                continue
            pid = row["id"]
            if len(pid) != PLAN_ID_LEN:
                continue
            state = row["STATE"]
            if state in EXCLUDED_STATES:
                continue
            if not row.get("service_area_id"):
                continue
            out[pid] = state
    print(f"plans: read={n_total}, kept={len(out)}", file=sys.stderr)
    return out


def load_age_curve() -> dict[str, list[Decimal]]:
    by_state: dict[str, dict[int, Decimal]] = defaultdict(dict)
    src = DERIVED / "age_curve.csv"
    with src.open() as fh:
        for row in csv.DictReader(fh):
            state = row["state"].strip()
            age = int(row["age"])
            factor = Decimal(row["factor"])
            by_state[state][age] = factor
    out: dict[str, list[Decimal]] = {}
    for state, m in by_state.items():
        if all(a in m for a in AGES):
            out[state] = [m[a] for a in AGES]
    print(f"age_curve: {len(out)} states with full 0..64 coverage", file=sys.stderr)
    return out


def main() -> None:
    plan_state = load_plan_states()
    curve = load_age_curve()

    n_rows = 0
    n_rows_kept = 0
    n_compared = 0
    n_emitted = 0

    DST.parent.mkdir(parents=True, exist_ok=True)
    src = RAW / "cdc_pricings.csv"
    with src.open() as fh, DST.open("w", newline="") as out:
        reader = csv.DictReader(fh)
        age_cols = [f"age_{a}" for a in AGES]
        missing_cols = [c for c in age_cols if c not in (reader.fieldnames or [])]
        if missing_cols:
            raise SystemExit(f"missing age columns in cdc_pricings: {missing_cols[:5]}...")

        writer = csv.writer(out)
        writer.writerow([
            "plan_id",
            "rating_area_id",
            "state",
            "age",
            "ideon_price",
            "base_price",
            "age_21",
            "factor",
            "diff",
            "abs_diff",
        ])

        for row in reader:
            n_rows += 1
            if row["YEAR"] != PLAN_YEAR:
                continue
            if not is_truthy(row["IS_ACTIVE"]):
                continue
            pid = row["plan_id"]
            state = plan_state.get(pid)
            if state is None:
                continue
            if state not in curve:
                continue
            try:
                age_21 = Decimal(row["age_21"])
            except Exception:
                continue
            if age_21 <= 0:
                continue

            ra = row.get("rating_area_id") or ""
            factors = curve[state]
            n_rows_kept += 1

            for age in AGES:
                raw_str = row.get(age_cols[age], "") or ""
                if not raw_str:
                    continue
                try:
                    ideon_price = Decimal(raw_str)
                except Exception:
                    continue
                factor = factors[age]
                base_price = age_21 * factor
                diff = ideon_price - base_price
                abs_diff = -diff if diff < 0 else diff
                n_compared += 1

                if abs_diff <= THRESHOLD:
                    continue

                writer.writerow([
                    pid,
                    ra,
                    state,
                    age,
                    f"{ideon_price}",
                    f"{base_price}",
                    f"{age_21}",
                    f"{factor}",
                    f"{diff}",
                    f"{abs_diff}",
                ])
                n_emitted += 1

            if n_rows_kept % 10000 == 0:
                print(
                    f"  ... scanned {n_rows} rows, kept {n_rows_kept}, "
                    f"compared {n_compared}, emitted {n_emitted}",
                    file=sys.stderr,
                )

    print(
        f"\nDONE. scanned={n_rows}, kept_rows={n_rows_kept}, "
        f"comparisons={n_compared}, emitted={n_emitted} (abs_diff > ${THRESHOLD})",
        file=sys.stderr,
    )
    print(f"report -> {DST.relative_to(ROOT)}", file=sys.stderr)


if __name__ == "__main__":
    main()
