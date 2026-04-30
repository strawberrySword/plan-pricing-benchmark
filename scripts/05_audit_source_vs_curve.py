#!/usr/bin/env python3
"""Phase-1 step 7: correctness audit.

Compares the raw per-age columns from cdc_pricings against the curve-model form
(age_21 * age_curve[plan.state, age]) for every (plan_id, rating_area_id, age)
in scope.

Why this matters: cells 3-6 derive every per-age premium as
    base_premium = source.age_21 * age_curve[state, age]
The pipeline assumes that's what the source already encodes. If raw age_N
columns disagree meaningfully, our derivation is "semantically equivalent" only
modulo whatever process produced age_N. This audit quantifies that.

Comparison units: (plan_id, rating_area_id, age) -> ~89k pricing rows * 65
ages = ~5.8M comparisons.

Buckets per comparison:
  exact       : |raw - expected| == 0  (Decimal-exact)
  rounding    : 0 <  |raw - expected| <= 0.01    (one-cent rounding bucket)
  meaningful  : |raw - expected| > 0.01

Filters applied (mirrors 02_build_denormalized.py for apples-to-apples):
  cdc_plans:   YEAR=2026, IS_ACTIVE=true, actively_marketed=true,
               length(id)=14, STATE not in (VT, NY)
  cdc_pricings: YEAR=2026, IS_ACTIVE=true, plan_id in kept plans, age_21 > 0
  Per row, per age: skip ages whose source column is missing/empty (do not
  count against any bucket; tracked separately).

Outputs:
  data/derived/correctness_summary.json  (machine-readable; consumed by the
                                          companion correctness.md writeup)
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
DERIVED = ROOT / "data" / "derived"
DST = DERIVED / "correctness_summary.json"

PLAN_YEAR = "2026"
EXCLUDED_STATES = {"VT", "NY"}
PLAN_ID_LEN = 14

ROUNDING_TOL = Decimal("0.01")
ZERO = Decimal("0")
AGES = list(range(0, 65))

# csv stdlib field-size limit defaults to 131072 which can choke on the wide
# pricings rows once we add more aggregation. Bump it.
csv.field_size_limit(sys.maxsize)


def is_truthy(v: str) -> bool:
    return v.strip().lower() == "true"


def load_plan_states() -> dict[str, str]:
    """plan_id -> state, with the same filters used by the denormalized build."""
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
    """state -> [factor_age_0, ..., factor_age_64]"""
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

    bucket = Counter()  # exact / rounding / meaningful
    bucket_per_state: dict[str, Counter] = defaultdict(Counter)
    bucket_per_age: dict[int, Counter] = defaultdict(Counter)

    n_rows = 0
    n_rows_kept = 0
    n_dropped_no_plan = 0
    n_dropped_inactive = 0
    n_dropped_year = 0
    n_dropped_no_state = 0
    n_dropped_no_curve = 0
    n_dropped_age21 = 0
    n_missing_age_cells = 0
    n_compared = 0
    n_age_col_missing = Counter()  # age -> count of rows missing this age col

    abs_diffs_top: list[tuple[Decimal, str, str, str, int, str, str]] = []
    # (abs_diff, plan_id, rating_area_id, state, age, raw_str, expected_str)
    rounding_max = ZERO
    overall_max = ZERO

    # For percentile-ish stats over absolute diff; bucket counts by 0.001 chunks
    # up to 1.00 then a tail. We avoid storing all 5.8M values.
    diff_hist = Counter()  # int(round(diff*1000)) -> count, capped at 100000 (=$100)
    HIST_CAP = 100_000

    rel_hist = Counter()  # int(round(rel*1000)) for relative diffs (raw vs expected)
    REL_CAP = 10_000  # 1000% relative

    src = RAW / "cdc_pricings.csv"
    with src.open() as fh:
        reader = csv.DictReader(fh)
        age_cols = [f"age_{a}" for a in AGES]
        # Sanity: confirm columns exist.
        missing_cols = [c for c in age_cols if c not in (reader.fieldnames or [])]
        if missing_cols:
            raise SystemExit(f"missing age columns in cdc_pricings: {missing_cols[:5]}...")

        for row in reader:
            n_rows += 1
            if row["YEAR"] != PLAN_YEAR:
                n_dropped_year += 1
                continue
            if not is_truthy(row["IS_ACTIVE"]):
                n_dropped_inactive += 1
                continue
            pid = row["plan_id"]
            state = plan_state.get(pid)
            if state is None:
                n_dropped_no_plan += 1
                continue
            if state not in curve:
                n_dropped_no_curve += 1
                continue
            try:
                age_21 = Decimal(row["age_21"])
            except Exception:
                n_dropped_age21 += 1
                continue
            if age_21 <= 0:
                n_dropped_age21 += 1
                continue

            ra = row.get("rating_area_id") or ""
            factors = curve[state]
            n_rows_kept += 1

            for age in AGES:
                raw_str = row.get(age_cols[age], "") or ""
                if not raw_str:
                    n_missing_age_cells += 1
                    n_age_col_missing[age] += 1
                    continue
                try:
                    raw = Decimal(raw_str)
                except Exception:
                    n_missing_age_cells += 1
                    n_age_col_missing[age] += 1
                    continue
                expected = age_21 * factors[age]
                diff = raw - expected
                abs_diff = -diff if diff < 0 else diff
                n_compared += 1

                if abs_diff == 0:
                    label = "exact"
                elif abs_diff <= ROUNDING_TOL:
                    label = "rounding"
                    if abs_diff > rounding_max:
                        rounding_max = abs_diff
                else:
                    label = "meaningful"

                bucket[label] += 1
                bucket_per_state[state][label] += 1
                bucket_per_age[age][label] += 1

                if abs_diff > overall_max:
                    overall_max = abs_diff

                # histogram of absolute diff (in tenths-of-cent buckets)
                key = int(abs_diff * 1000)
                if key > HIST_CAP:
                    key = HIST_CAP
                diff_hist[key] += 1

                # relative diff (vs expected) — guard expected==0
                if expected != 0:
                    rel = abs_diff / expected
                    rkey = int(rel * 1000)
                    if rkey > REL_CAP:
                        rkey = REL_CAP
                    rel_hist[rkey] += 1

                # keep top-50 worst disagreements
                if abs_diff > ZERO and (len(abs_diffs_top) < 50 or abs_diff > abs_diffs_top[0][0]):
                    abs_diffs_top.append((abs_diff, pid, ra, state, age, raw_str, str(expected)))
                    abs_diffs_top.sort(key=lambda t: t[0])
                    if len(abs_diffs_top) > 50:
                        abs_diffs_top = abs_diffs_top[-50:]

            if n_rows_kept % 10000 == 0:
                print(
                    f"  ... scanned {n_rows} rows, kept {n_rows_kept}, "
                    f"compared {n_compared}",
                    file=sys.stderr,
                )

    # ---- finalize ----------------------------------------------------------

    def pct(n: int) -> float:
        return (100.0 * n / n_compared) if n_compared else 0.0

    def percentile_from_hist(hist: Counter, total: int, p: float, cap: int, scale: Decimal) -> str:
        """Given a {bucket_int: count} histogram, return value at percentile p."""
        if total == 0:
            return "n/a"
        target = total * p / 100.0
        cum = 0
        for k in sorted(hist.keys()):
            cum += hist[k]
            if cum >= target:
                if k >= cap:
                    return f">={Decimal(cap) * scale}"
                return str(Decimal(k) * scale)
        return "n/a"

    abs_p50 = percentile_from_hist(diff_hist, n_compared, 50, HIST_CAP, Decimal("0.001"))
    abs_p95 = percentile_from_hist(diff_hist, n_compared, 95, HIST_CAP, Decimal("0.001"))
    abs_p99 = percentile_from_hist(diff_hist, n_compared, 99, HIST_CAP, Decimal("0.001"))
    abs_p999 = percentile_from_hist(diff_hist, n_compared, 99.9, HIST_CAP, Decimal("0.001"))

    rel_total = sum(rel_hist.values())
    rel_p50 = percentile_from_hist(rel_hist, rel_total, 50, REL_CAP, Decimal("0.001"))
    rel_p95 = percentile_from_hist(rel_hist, rel_total, 95, REL_CAP, Decimal("0.001"))
    rel_p99 = percentile_from_hist(rel_hist, rel_total, 99, REL_CAP, Decimal("0.001"))
    rel_p999 = percentile_from_hist(rel_hist, rel_total, 99.9, REL_CAP, Decimal("0.001"))

    # state breakdown — sort by meaningful share desc, then by state
    state_rows = []
    for state, c in bucket_per_state.items():
        tot = c["exact"] + c["rounding"] + c["meaningful"]
        if tot == 0:
            continue
        state_rows.append({
            "state": state,
            "compared": tot,
            "exact": c["exact"],
            "rounding": c["rounding"],
            "meaningful": c["meaningful"],
            "exact_pct": round(100.0 * c["exact"] / tot, 4),
            "rounding_pct": round(100.0 * c["rounding"] / tot, 4),
            "meaningful_pct": round(100.0 * c["meaningful"] / tot, 4),
        })
    state_rows.sort(key=lambda r: (-r["meaningful_pct"], r["state"]))

    age_rows = []
    for age in AGES:
        c = bucket_per_age[age]
        tot = c["exact"] + c["rounding"] + c["meaningful"]
        if tot == 0:
            continue
        age_rows.append({
            "age": age,
            "compared": tot,
            "exact": c["exact"],
            "rounding": c["rounding"],
            "meaningful": c["meaningful"],
            "exact_pct": round(100.0 * c["exact"] / tot, 4),
            "rounding_pct": round(100.0 * c["rounding"] / tot, 4),
            "meaningful_pct": round(100.0 * c["meaningful"] / tot, 4),
        })

    top_disagreements = [
        {
            "abs_diff": str(abs_diff),
            "plan_id": pid,
            "rating_area_id": ra,
            "state": state,
            "age": age,
            "raw_age_n": raw_str,
            "expected_age_21_x_factor": exp_str,
        }
        for (abs_diff, pid, ra, state, age, raw_str, exp_str) in reversed(abs_diffs_top)
    ]

    summary = {
        "input": {
            "cdc_pricings_rows_total": n_rows,
            "cdc_pricings_rows_kept": n_rows_kept,
            "dropped_year_mismatch": n_dropped_year,
            "dropped_inactive": n_dropped_inactive,
            "dropped_no_plan_match": n_dropped_no_plan,
            "dropped_no_state_curve": n_dropped_no_curve,
            "dropped_bad_age21": n_dropped_age21,
            "missing_age_cells_skipped": n_missing_age_cells,
        },
        "comparisons": {
            "total": n_compared,
            "exact": bucket["exact"],
            "rounding": bucket["rounding"],
            "meaningful": bucket["meaningful"],
            "exact_pct": round(pct(bucket["exact"]), 6),
            "rounding_pct": round(pct(bucket["rounding"]), 6),
            "meaningful_pct": round(pct(bucket["meaningful"]), 6),
            "tolerance_dollars": str(ROUNDING_TOL),
        },
        "abs_diff_dollars": {
            "max_overall": str(overall_max),
            "max_within_rounding_bucket": str(rounding_max),
            "p50": abs_p50,
            "p95": abs_p95,
            "p99": abs_p99,
            "p99_9": abs_p999,
        },
        "relative_diff": {
            "p50": rel_p50,
            "p95": rel_p95,
            "p99": rel_p99,
            "p99_9": rel_p999,
            "compared_with_expected_nonzero": rel_total,
        },
        "by_state": state_rows,
        "by_age": age_rows,
        "top_50_disagreements": top_disagreements,
        "missing_age_cells_by_age": {str(k): v for k, v in sorted(n_age_col_missing.items())},
    }

    DST.parent.mkdir(parents=True, exist_ok=True)
    with DST.open("w") as fh:
        json.dump(summary, fh, indent=2)

    print(
        f"\nDONE. compared={n_compared}, "
        f"exact={bucket['exact']} ({pct(bucket['exact']):.4f}%), "
        f"rounding={bucket['rounding']} ({pct(bucket['rounding']):.4f}%), "
        f"meaningful={bucket['meaningful']} ({pct(bucket['meaningful']):.4f}%)",
        file=sys.stderr,
    )
    print(f"max abs diff overall: ${overall_max}", file=sys.stderr)
    print(f"summary -> {DST.relative_to(ROOT)}", file=sys.stderr)


if __name__ == "__main__":
    main()
