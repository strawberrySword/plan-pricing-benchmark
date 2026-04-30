#!/usr/bin/env python3
"""Build data/derived/age_curve.csv.

Source: zorro-ts/apps/monolith/prisma/seed/csv/age-factor-table.csv (production
seed loaded into sf_premium_age_factor).

Columns kept: state_code -> state, age, premium_coef -> factor.
Ages restricted to 0..64 to match the cdc_pricings age range (age_0..age_64).
All states retained verbatim (including VT/NY); the project filters those out
at the plan-ingest layer, not here.
"""

from __future__ import annotations

import csv
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = Path("/Users/shaharglam/work/zorro-ts/apps/monolith/prisma/seed/csv/age-factor-table.csv")
DST = ROOT / "data" / "derived" / "age_curve.csv"

MIN_AGE, MAX_AGE = 0, 64


def main() -> None:
    if not SRC.exists():
        raise SystemExit(f"source CSV not found: {SRC}")

    rows_in = 0
    rows_out = 0
    seen: set[tuple[str, int]] = set()

    DST.parent.mkdir(parents=True, exist_ok=True)
    with SRC.open() as fh_in, DST.open("w", newline="") as fh_out:
        reader = csv.DictReader(fh_in)
        required = {"state_code", "age", "premium_coef"}
        missing = required - set(reader.fieldnames or [])
        if missing:
            raise SystemExit(f"source CSV missing columns: {missing}")

        writer = csv.writer(fh_out)
        writer.writerow(["state", "age", "factor"])
        for row in reader:
            rows_in += 1
            try:
                age = int(row["age"])
            except (TypeError, ValueError):
                continue
            if age < MIN_AGE or age > MAX_AGE:
                continue
            state = row["state_code"].strip()
            if not state:
                continue
            try:
                factor = Decimal(row["premium_coef"])
            except Exception:
                continue
            key = (state, age)
            if key in seen:
                continue
            seen.add(key)
            writer.writerow([state, age, str(factor)])
            rows_out += 1

    states = {s for (s, _) in seen}
    print(f"read {rows_in} rows from source")
    print(f"wrote {rows_out} rows to {DST.relative_to(ROOT)}")
    print(f"states: {len(states)}, ages 0..64 expected per state")
    expected = len(states) * (MAX_AGE - MIN_AGE + 1)
    if rows_out != expected:
        print(f"WARN: rows_out={rows_out} != states*65={expected} (some states missing ages)")


if __name__ == "__main__":
    main()
