#!/usr/bin/env python3
"""Pre-filter the four raw CDC CSVs into compact cell-1 inputs.

Each output CSV carries only the columns referenced by the cell-1 query
schema in queries.md, with rows filtered to YEAR=2026 + IS_ACTIVE=true.
This is the same row scope used by phase-1 derivations, so cell-1 row
counts will line up with the denormalized output.

Outputs land in data/derived/cdc_filtered/:
  - plans.csv               (id, state, year, service_area_id, actively_marketed, is_active)
  - pricings.csv            (plan_id, year, rating_area_id, age_0..age_64)  -- tobacco/single dropped
  - zip_counties.csv        (rating_area_id, year, county_id, zip_code_id)
  - service_area_zip_counties.csv (service_area_id, county_id, zip_code_id, year)

Plans filter additionally drops VT/NY (community-rated states are out of
scope) and plan_ids with length != 14, matching the phase-1 build. The
filtered pricings/zip-counties/service-area files retain only rows that
survive the plans filter — keeps cell 1's PK loads honest.
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
RAW = ROOT / "data" / "raw"
DST_DIR = ROOT / "data" / "derived" / "cdc_filtered"

PLAN_YEAR = "2026"
EXCLUDED_STATES = {"VT", "NY"}
PLAN_ID_LEN = 14

# csv field-size limit — some CDC rows have huge text blobs. Crank it.
csv.field_size_limit(sys.maxsize)


def is_truthy(v: str) -> bool:
    return v.strip().lower() == "true"


def filter_plans() -> tuple[set[str], set[str]]:
    """Returns (kept_plan_ids, kept_service_area_ids)."""
    src = RAW / "cdc_plans.csv"
    dst = DST_DIR / "plans.csv"
    cols = ["id", "STATE", "YEAR", "service_area_id", "actively_marketed", "IS_ACTIVE"]
    out_cols = ["id", "state", "year", "service_area_id", "actively_marketed", "is_active"]
    n_in = n_out = 0
    plan_ids: set[str] = set()
    sa_ids: set[str] = set()
    with src.open() as fh_in, dst.open("w", newline="") as fh_out:
        reader = csv.DictReader(fh_in)
        writer = csv.writer(fh_out)
        writer.writerow(out_cols)
        for row in reader:
            n_in += 1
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
            sa_id = row["service_area_id"]
            if not sa_id:
                continue
            writer.writerow([pid, state, row["YEAR"], sa_id, "true", "true"])
            plan_ids.add(pid)
            sa_ids.add(sa_id)
            n_out += 1
    print(f"plans:    read={n_in:>9}  kept={n_out:>9}  unique_plan_ids={len(plan_ids)}  unique_sa_ids={len(sa_ids)}", file=sys.stderr)
    return plan_ids, sa_ids


def filter_pricings(kept_plan_ids: set[str]) -> set[str]:
    """Returns the set of (rating_area_id) values kept (so we can prune zip_counties)."""
    src = RAW / "cdc_pricings.csv"
    dst = DST_DIR / "pricings.csv"
    age_cols = [f"age_{a}" for a in range(65)]
    out_cols = ["plan_id", "year", "rating_area_id", *age_cols]
    rating_areas: set[str] = set()
    n_in = n_out = n_zero = 0
    with src.open() as fh_in, dst.open("w", newline="") as fh_out:
        reader = csv.DictReader(fh_in)
        writer = csv.writer(fh_out)
        writer.writerow(out_cols)
        # PK in our PG table is (plan_id, year, rating_area_id); CDC may have
        # duplicates if a plan changes; collapse to last wins.
        seen: set[tuple[str, str, str]] = set()
        for row in reader:
            n_in += 1
            if row["YEAR"] != PLAN_YEAR:
                continue
            if not is_truthy(row["IS_ACTIVE"]):
                continue
            pid = row["plan_id"]
            if pid not in kept_plan_ids:
                continue
            ra = row["rating_area_id"]
            if not ra:
                continue
            try:
                age_21 = float(row["age_21"])
            except (TypeError, ValueError):
                continue
            if age_21 <= 0:
                n_zero += 1
                continue
            pk = (pid, row["YEAR"], ra)
            if pk in seen:
                continue
            seen.add(pk)
            writer.writerow([pid, row["YEAR"], ra, *(row[c] for c in age_cols)])
            rating_areas.add(ra)
            n_out += 1
    print(f"pricings: read={n_in:>9}  kept={n_out:>9}  dropped[age_21<=0]={n_zero}  rating_areas={len(rating_areas)}", file=sys.stderr)
    return rating_areas


def filter_zip_counties(kept_rating_areas: set[str]) -> set[tuple[int, int]]:
    """Returns set of (county_id, zip_code_id) pairs kept."""
    src = RAW / "cdc_zip_counties.csv"
    dst = DST_DIR / "zip_counties.csv"
    out_cols = ["rating_area_id", "year", "county_id", "zip_code_id"]
    n_in = n_out = 0
    pairs: set[tuple[int, int]] = set()
    seen: set[tuple[str, str, int, int]] = set()
    with src.open() as fh_in, dst.open("w", newline="") as fh_out:
        reader = csv.DictReader(fh_in)
        writer = csv.writer(fh_out)
        writer.writerow(out_cols)
        for row in reader:
            n_in += 1
            if row["YEAR"] != PLAN_YEAR:
                continue
            if not is_truthy(row["IS_ACTIVE"]):
                continue
            ra = row["rating_area_id"]
            if not ra or ra not in kept_rating_areas:
                continue
            try:
                cid = int(row["county_id"])
                zid = int(row["zip_code_id"])
            except (TypeError, ValueError):
                continue
            pk = (ra, row["YEAR"], cid, zid)
            if pk in seen:
                continue
            seen.add(pk)
            writer.writerow([ra, row["YEAR"], cid, zid])
            pairs.add((cid, zid))
            n_out += 1
    print(f"zip_cnt:  read={n_in:>9}  kept={n_out:>9}  distinct(county,zip)={len(pairs)}", file=sys.stderr)
    return pairs


def filter_service_area_zip_counties(kept_sa_ids: set[str]) -> int:
    src = RAW / "cdc_service_area_zip_counties.csv"
    dst = DST_DIR / "service_area_zip_counties.csv"
    out_cols = ["service_area_id", "county_id", "zip_code_id", "year"]
    n_in = n_out = 0
    seen: set[tuple[str, int, int, str]] = set()
    with src.open() as fh_in, dst.open("w", newline="") as fh_out:
        reader = csv.DictReader(fh_in)
        writer = csv.writer(fh_out)
        writer.writerow(out_cols)
        for row in reader:
            n_in += 1
            if row["YEAR"] != PLAN_YEAR:
                continue
            if not is_truthy(row["IS_ACTIVE"]):
                continue
            sa_id = row["service_area_id"]
            if not sa_id or sa_id not in kept_sa_ids:
                continue
            try:
                cid = int(row["county_id"])
                zid = int(row["zip_code_id"])
            except (TypeError, ValueError):
                continue
            pk = (sa_id, cid, zid, row["YEAR"])
            if pk in seen:
                continue
            seen.add(pk)
            writer.writerow([sa_id, cid, zid, row["YEAR"]])
            n_out += 1
    print(f"sa_zip:   read={n_in:>9}  kept={n_out:>9}", file=sys.stderr)
    return n_out


def main() -> None:
    DST_DIR.mkdir(parents=True, exist_ok=True)
    plan_ids, sa_ids = filter_plans()
    rating_areas = filter_pricings(plan_ids)
    filter_zip_counties(rating_areas)
    filter_service_area_zip_counties(sa_ids)
    print(f"\nfiltered CDC inputs ready in {DST_DIR.relative_to(ROOT)}", file=sys.stderr)


if __name__ == "__main__":
    main()
