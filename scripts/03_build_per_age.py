#!/usr/bin/env python3
"""Build data/derived/row_per_age.csv and data/derived/col_per_age.csv.

Both are derived from data/derived/denormalized.csv (one row per
(plan, zip, fips, plan_year)) and data/derived/age_curve.csv (state-keyed factor
schedule). Each per-age premium is materialised as

    base_premium_age = source.age_21 * age_curve[plan.state, age]

where source.age_21 is exactly denormalized.base_premium (we excluded VT/NY at
ingest, so base_premium is the age_21 column verbatim, never `single`). This
is the same value cells 1 and 2 compute at query time via JOIN to age_curve;
cells 3-6 store the result.

Decimals are kept in full precision (Python Decimal) so PG NUMERIC and
Cassandra DECIMAL ingest the exact computed value.

Outputs:

  row_per_age.csv columns:
    zip_code, plan_year, plan_id, age, base_premium,
    fips_code, rating_area, state_code

  col_per_age.csv columns:
    zip_code, plan_year, plan_id, fips_code, rating_area, state_code,
    age_0, age_1, ..., age_64
"""

from __future__ import annotations

import csv
import sys
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DERIVED = ROOT / "data" / "derived"
SRC_DENORM = DERIVED / "denormalized.csv"
SRC_CURVE = DERIVED / "age_curve.csv"
DST_ROW = DERIVED / "row_per_age.csv"
DST_COL = DERIVED / "col_per_age.csv"

MIN_AGE, MAX_AGE = 0, 64
AGES = range(MIN_AGE, MAX_AGE + 1)
AGE_COLS = [f"age_{a}" for a in AGES]


def load_age_curve() -> dict[str, list[Decimal]]:
    """state -> [factor_age_0, factor_age_1, ..., factor_age_64]"""
    by_state: dict[str, dict[int, Decimal]] = {}
    with SRC_CURVE.open() as fh:
        for row in csv.DictReader(fh):
            state = row["state"].strip()
            age = int(row["age"])
            factor = Decimal(row["factor"])
            by_state.setdefault(state, {})[age] = factor

    out: dict[str, list[Decimal]] = {}
    for state, m in by_state.items():
        missing = [a for a in AGES if a not in m]
        if missing:
            print(f"WARN: state {state} missing ages {missing} in age_curve; skipping state",
                  file=sys.stderr)
            continue
        out[state] = [m[a] for a in AGES]
    print(f"age_curve: {len(out)} states with full 0..64 coverage", file=sys.stderr)
    return out


def main() -> None:
    if not SRC_DENORM.exists():
        raise SystemExit(f"missing {SRC_DENORM}; run 02_build_denormalized.py first")
    if not SRC_CURVE.exists():
        raise SystemExit(f"missing {SRC_CURVE}; run 01_build_age_curve.py first")

    curve = load_age_curve()

    n_in = 0
    n_row_out = 0
    n_col_out = 0
    n_skip_state = 0
    skipped_states: dict[str, int] = {}

    with (
        SRC_DENORM.open() as fh_in,
        DST_ROW.open("w", newline="") as fh_row,
        DST_COL.open("w", newline="") as fh_col,
    ):
        reader = csv.DictReader(fh_in)
        w_row = csv.writer(fh_row)
        w_col = csv.writer(fh_col)

        w_row.writerow([
            "zip_code", "plan_year", "plan_id", "age", "base_premium",
            "fips_code", "rating_area", "state_code",
        ])
        w_col.writerow([
            "zip_code", "plan_year", "plan_id", "fips_code", "rating_area", "state_code",
            *AGE_COLS,
        ])

        for row in reader:
            n_in += 1
            state = row["state_code"]
            factors = curve.get(state)
            if factors is None:
                n_skip_state += 1
                skipped_states[state] = skipped_states.get(state, 0) + 1
                continue

            base = Decimal(row["base_premium"])
            zip_code = row["zip_code"]
            plan_year = row["plan_year"]
            plan_id = row["plan_id"]
            fips = row["fips_code"]
            ra = row["rating_area"]

            per_age = [base * f for f in factors]
            per_age_str = [str(v) for v in per_age]

            for age, premium_str in zip(AGES, per_age_str):
                w_row.writerow([zip_code, plan_year, plan_id, age, premium_str, fips, ra, state])
                n_row_out += 1

            w_col.writerow([zip_code, plan_year, plan_id, fips, ra, state, *per_age_str])
            n_col_out += 1

    print(f"denormalized rows read: {n_in}", file=sys.stderr)
    if n_skip_state:
        print(f"skipped {n_skip_state} rows (state not in age_curve): {skipped_states}", file=sys.stderr)
    print(f"row_per_age rows written: {n_row_out}  -> {DST_ROW.relative_to(ROOT)}", file=sys.stderr)
    print(f"col_per_age rows written: {n_col_out}  -> {DST_COL.relative_to(ROOT)}", file=sys.stderr)
    expected_row = n_col_out * (MAX_AGE - MIN_AGE + 1)
    if n_row_out != expected_row:
        print(f"WARN: row_per_age={n_row_out} != col_per_age*65={expected_row}", file=sys.stderr)


if __name__ == "__main__":
    main()
