#!/usr/bin/env python3
"""Build data/derived/denormalized.csv.

Mirrors the PySpark pipeline silver/normalize_plan_pricing.py: 4-way INNER JOIN
over the four CDC tables, distinct() projection. Differences from the prod
pipeline (called out in writeup):

  * VT and NY plans are excluded at the plans filter (the project sidesteps the
    `single`-column branch). For all retained plans, base_premium = age_21.
  * Plan id length filter is == 14 only (the project's queries.md scope; prod
    also keeps "-13" suffixed ids).
  * Pipeline also drops plans where age_21 <= 0 ("zero-premium plans"); we do
    the same.

Filters applied per source:
  * cdc_plans:   IS_ACTIVE=true, YEAR=2026, actively_marketed=true,
                 length(id)=14, STATE not in (VT, NY)
  * cdc_pricings: IS_ACTIVE=true, YEAR=2026, plan_id present in kept plans,
                  age_21 > 0
  * cdc_zip_counties: IS_ACTIVE=true, YEAR=2026
  * cdc_service_area_zip_counties: IS_ACTIVE=true, YEAR=2026

Join chain (matches normalize_plan_pricing.build_pricing_dataset):
  plans  pl
    JOIN pricings  pr ON pl.id = pr.plan_id AND pl.year = pr.year
    JOIN zip_counties zc ON pr.rating_area_id = zc.rating_area_id AND pr.year = zc.year
    JOIN service_area_zip_counties sa ON pl.service_area_id = sa.service_area_id
                                     AND zc.county_id = sa.county_id
                                     AND zc.zip_code_id = sa.zip_code_id
                                     AND pl.year = sa.year

Output columns (matches sf_plan_pricing_zip minus the prod-only county_name,
state_price_factor, base_premium_stand which the pipeline does not populate):
  state_code, fips_code, zip_code, plan_id, rating_area, base_premium, plan_year

rating_area is formatted "CA01" -> "CA-01" per format_rating_area_column().
"""

from __future__ import annotations

import csv
import sys
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
DST = ROOT / "data" / "derived" / "denormalized.csv"

PLAN_YEAR = "2026"
EXCLUDED_STATES = {"VT", "NY"}
PLAN_ID_LEN = 14


def is_truthy(v: str) -> bool:
    return v.strip().lower() == "true"


def fmt_rating_area(ra: str) -> str:
    if len(ra) >= 4:
        return f"{ra[0:2]}-{ra[2:4]}"
    return ra


def load_plans() -> dict[str, tuple[str, str]]:
    """plan_id -> (state, service_area_id), pre-filtered."""
    out: dict[str, tuple[str, str]] = {}
    src = RAW / "cdc_plans.csv"
    n_total = 0
    n_kept = 0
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
            sa_id = row["service_area_id"]
            if not sa_id:
                continue
            out[pid] = (state, sa_id)
            n_kept += 1
    print(f"plans: read={n_total}, kept={n_kept} (unique plan_ids={len(out)})", file=sys.stderr)
    return out


def load_pricings(kept_plans: set[str]) -> dict[tuple[str, str], Decimal]:
    """(plan_id, rating_area_id) -> Decimal age_21, pre-filtered."""
    out: dict[tuple[str, str], Decimal] = {}
    src = RAW / "cdc_pricings.csv"
    n_total = 0
    n_kept = 0
    n_zero = 0
    n_unmatched_plan = 0
    with src.open() as fh:
        for row in csv.DictReader(fh):
            n_total += 1
            if row["YEAR"] != PLAN_YEAR:
                continue
            if not is_truthy(row["IS_ACTIVE"]):
                continue
            pid = row["plan_id"]
            if pid not in kept_plans:
                n_unmatched_plan += 1
                continue
            ra = row["rating_area_id"]
            if not ra:
                continue
            try:
                age_21 = Decimal(row["age_21"])
            except Exception:
                continue
            if age_21 <= 0:
                n_zero += 1
                continue
            out[(pid, ra)] = age_21
            n_kept += 1
    print(
        f"pricings: read={n_total}, kept={n_kept}, "
        f"dropped[no-plan]={n_unmatched_plan}, dropped[age_21<=0]={n_zero}",
        file=sys.stderr,
    )
    return out


def load_zip_counties() -> dict[str, set[tuple[int, int]]]:
    """rating_area_id -> set[(county_id, zip_code_id)]."""
    out: dict[str, set[tuple[int, int]]] = defaultdict(set)
    src = RAW / "cdc_zip_counties.csv"
    n_total = 0
    n_kept = 0
    with src.open() as fh:
        for row in csv.DictReader(fh):
            n_total += 1
            if row["YEAR"] != PLAN_YEAR:
                continue
            if not is_truthy(row["IS_ACTIVE"]):
                continue
            ra = row["rating_area_id"]
            if not ra:
                continue
            try:
                cid = int(row["county_id"])
                zid = int(row["zip_code_id"])
            except (TypeError, ValueError):
                continue
            out[ra].add((cid, zid))
            n_kept += 1
    n_pairs = sum(len(v) for v in out.values())
    print(
        f"zip_counties: read={n_total}, kept={n_kept}, "
        f"rating_areas={len(out)}, distinct(ra,county,zip)={n_pairs}",
        file=sys.stderr,
    )
    return out


def load_service_area_zip_counties() -> set[tuple[str, int, int]]:
    """set[(service_area_id, county_id, zip_code_id)]."""
    out: set[tuple[str, int, int]] = set()
    src = RAW / "cdc_service_area_zip_counties.csv"
    n_total = 0
    n_kept = 0
    with src.open() as fh:
        for row in csv.DictReader(fh):
            n_total += 1
            if row["YEAR"] != PLAN_YEAR:
                continue
            if not is_truthy(row["IS_ACTIVE"]):
                continue
            sa_id = row["service_area_id"]
            if not sa_id:
                continue
            try:
                cid = int(row["county_id"])
                zid = int(row["zip_code_id"])
            except (TypeError, ValueError):
                continue
            out.add((sa_id, cid, zid))
            n_kept += 1
    print(
        f"service_area_zip_counties: read={n_total}, kept={n_kept}, "
        f"distinct(sa,county,zip)={len(out)}",
        file=sys.stderr,
    )
    return out


def main() -> None:
    plans = load_plans()
    pricings = load_pricings(set(plans))
    zc = load_zip_counties()
    sa = load_service_area_zip_counties()

    DST.parent.mkdir(parents=True, exist_ok=True)
    n_emitted = 0
    n_pricings_with_match = 0
    seen_pk: set[tuple[str, int, int, str]] = set()  # (plan_id, fips, zip, plan_year)

    with DST.open("w", newline="") as fh_out:
        w = csv.writer(fh_out)
        w.writerow(["state_code", "fips_code", "zip_code", "plan_id", "rating_area", "base_premium", "plan_year"])

        for (plan_id, ra), age_21 in pricings.items():
            state, sa_id = plans[plan_id]
            ra_pairs = zc.get(ra)
            if not ra_pairs:
                continue
            had_match = False
            ra_fmt = fmt_rating_area(ra)
            base_str = str(age_21)
            for (cid, zid) in ra_pairs:
                if (sa_id, cid, zid) in sa:
                    pk = (plan_id, cid, zid, PLAN_YEAR)
                    if pk in seen_pk:
                        continue
                    seen_pk.add(pk)
                    w.writerow([state, cid, zid, plan_id, ra_fmt, base_str, PLAN_YEAR])
                    n_emitted += 1
                    had_match = True
            if had_match:
                n_pricings_with_match += 1

    print(f"emitted {n_emitted} denormalized rows -> {DST.relative_to(ROOT)}", file=sys.stderr)
    print(f"  pricings with at least one zip match: {n_pricings_with_match} / {len(pricings)}", file=sys.stderr)
    print(f"  distinct (plan, fips, zip, year) keys: {len(seen_pk)}", file=sys.stderr)


if __name__ == "__main__":
    main()
