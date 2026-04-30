#!/usr/bin/env python3
"""Export the CMS age curve in the legacy 7-column seed format.

The current prod `sf_premium_age_factor` schema (pre-band-drop migration) has
seven NOT NULL columns:

    state_code     TEXT
    age            INTEGER
    premium_factor DECIMAL
    band_5         TEXT
    band_10        TEXT
    band_5_factor  DECIMAL
    band_10_factor DECIMAL

The 3-column seed file we just wrote (state_code, age, premium_factor) cannot
load into that table without violating the NOT NULL constraints on the four
band columns. This script emits the same data with placeholder values for the
band columns so the file can be COPY-loaded into prod immediately, and the
placeholders disappear when the band-drop migration runs.

Placeholders (must be NOT-NULL-safe under Postgres CSV \copy, which reads
unquoted empty fields as NULL):
    band_5         = '-'
    band_10        = '-'
    band_5_factor  = 0
    band_10_factor = 0

Output: data/derived/age-factor-table-with-band-placeholders.csv

Load command (one-off, run from anywhere with prod psql access):
    \\copy sf_premium_age_factor(state_code, age, premium_factor, band_5,
        band_10, band_5_factor, band_10_factor)
        FROM 'age-factor-table-with-band-placeholders.csv'
        DELIMITER ',' CSV HEADER;
"""

from __future__ import annotations

import csv
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "data" / "derived" / "cms_age_curve.csv"
DST = ROOT / "data" / "derived" / "age-factor-table-with-band-placeholders.csv"

BAND_5_PLACEHOLDER = "-"
BAND_10_PLACEHOLDER = "-"
BAND_5_FACTOR_PLACEHOLDER = "0"
BAND_10_FACTOR_PLACEHOLDER = "0"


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
        writer.writerow([
            "state_code",
            "age",
            "premium_factor",
            "band_5",
            "band_10",
            "band_5_factor",
            "band_10_factor",
        ])
        for row in reader:
            rows_in += 1
            writer.writerow([
                row["state"],
                row["age"],
                row["factor"],
                BAND_5_PLACEHOLDER,
                BAND_10_PLACEHOLDER,
                BAND_5_FACTOR_PLACEHOLDER,
                BAND_10_FACTOR_PLACEHOLDER,
            ])
            rows_out += 1

    print(f"read  {rows_in} rows from {SRC.relative_to(ROOT)}")
    print(f"wrote {rows_out} rows to {DST.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
