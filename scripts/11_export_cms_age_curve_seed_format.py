#!/usr/bin/env python3
"""Export data/derived/cms_age_curve.csv into the prod seed CSV format.

Seed format (after the planned schema change that drops band_5 / band_10 /
band_5_factor / band_10_factor):

    state_code,age,premium_factor
    AL,0,0.635
    ...

This script does only a column rename + projection — no value transformation.
The factors are already normalized to age-21 = 1.0 by 09_build_cms_age_curve.py,
which matches what the prod model expects.

Output: data/derived/cms_age_curve_seed_format.csv
"""

from __future__ import annotations

import csv
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "data" / "derived" / "cms_age_curve.csv"
DST = ROOT / "data" / "derived" / "cms_age_curve_seed_format.csv"


def main() -> None:
    if not SRC.exists():
        raise SystemExit(f"source not found: {SRC} (run 09_build_cms_age_curve.py first)")

    rows_in = 0
    rows_out = 0
    DST.parent.mkdir(parents=True, exist_ok=True)
    with SRC.open() as fh_in, DST.open("w", newline="") as fh_out:
        reader = csv.DictReader(fh_in)
        required = {"state", "age", "factor"}
        missing = required - set(reader.fieldnames or [])
        if missing:
            raise SystemExit(f"source CSV missing columns: {missing}")

        writer = csv.writer(fh_out)
        writer.writerow(["state_code", "age", "premium_factor"])
        for row in reader:
            rows_in += 1
            writer.writerow([row["state"], row["age"], row["factor"]])
            rows_out += 1

    print(f"read  {rows_in} rows from {SRC.relative_to(ROOT)}")
    print(f"wrote {rows_out} rows to {DST.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
