"""Benchmark inputs for phase 5.

Separate from correctness inputs (`harness/correctness.py`) — these are the
production-shaped inputs the latency tables will be reported against.

Single-point inputs (30) are stratified by zip fanout (high / mid / low),
all in CA, with ages spread across [0, 64]. Real fanout numbers (`expected_n_plans`)
are queried from the loaded data and pinned here so the writeup can quote
them; the bench doesn't enforce that result counts match (that's the
correctness gate's job).

Batch censuses (10) cover the axes plan.md§Phase-5 calls out: zip-spread
(all-same-metro / mixed within state / mixed across states) and age
distribution. Each is ~50 employees.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Tuple

Employee = Tuple[int, int]
PLAN_YEAR = 2026


# ============================================================
# Single-point inputs — 30 total, 10 per fanout bucket
# ============================================================

@dataclass(frozen=True)
class SinglePointInput:
    input_id: int
    zip_code: int
    age: int
    state: str
    bucket: str           # "high" | "mid" | "low"
    expected_n_plans: int  # from data exploration; for writeup, not enforced


# CA zips chosen from data exploration (see Phase-5 status in plan.md):
#   high (78–103 plans/zip): 90638, 91759, 90623, 90630, 90631, 92274, 93560, 93243, 91361, 91307
#   mid  (50–57):            92301, 92368, 92070, 90140, 90205, 92036, 92342, 92356, 92536, 92275
#   low  (15–20):            89019, 90085, 90099, 90311, 90671, 91382, 91618, 91714, 91804, 91896
# Ages cycle through [0, 18, 30, 45, 60, 64, 25, 50, 35, 40] — spans the full
# age curve and avoids clustering on any single decile.

_HIGH_ZIPS_CA = [
    (90638, 103), (91759, 103), (90623, 98), (90630, 98), (90631, 98),
    (92274, 88),  (93560, 88),  (93243, 83), (91361, 78), (91307, 78),
]
_MID_ZIPS_CA = [
    (92301, 57), (92368, 57), (92070, 53), (90140, 52), (90205, 52),
    (92036, 52), (92342, 52), (92356, 52), (92536, 52), (92275, 50),
]
_LOW_ZIPS_CA = [
    (89019, 20), (90085, 15), (90099, 15), (90311, 15), (90671, 15),
    (91382, 15), (91618, 15), (91714, 15), (91804, 15), (91896, 15),
]

# Note: 89019 is in CA's data row but is actually a Nevada ZIP — kept because
# the loaded sf_plan_pricing_zip rows for it are state_code='CA' (multi-state
# rating-area artifact). Treated as "CA-style" for the bench.
_AGE_CYCLE = [0, 18, 30, 45, 60, 64, 25, 50, 35, 40]


def _build_single_point() -> List[SinglePointInput]:
    out: List[SinglePointInput] = []
    iid = 0
    for bucket, zips in (("high", _HIGH_ZIPS_CA), ("mid", _MID_ZIPS_CA), ("low", _LOW_ZIPS_CA)):
        for i, (zc, n_plans) in enumerate(zips):
            age = _AGE_CYCLE[i % len(_AGE_CYCLE)]
            out.append(SinglePointInput(
                input_id=iid, zip_code=zc, age=age,
                state="CA", bucket=bucket, expected_n_plans=n_plans,
            ))
            iid += 1
    return out


SINGLE_POINT_INPUTS: List[SinglePointInput] = _build_single_point()
assert len(SINGLE_POINT_INPUTS) == 30, len(SINGLE_POINT_INPUTS)


# ============================================================
# Batch censuses — 10 total, ~50 employees each
# ============================================================

@dataclass(frozen=True)
class BatchInput:
    census_id: int
    label: str
    description: str
    employees: List[Employee]


def _ages_spread(n: int, lo: int = 22, hi: int = 64) -> List[int]:
    """Deterministic ages spread across [lo, hi]."""
    if n <= 1:
        return [(lo + hi) // 2]
    step = (hi - lo) / (n - 1)
    return [int(lo + step * i) for i in range(n)]


def _ages_tight(n: int, center: int = 35, spread: int = 5) -> List[int]:
    """Ages clustered around `center` (e.g., a young workforce)."""
    return [center + (i % (2 * spread + 1) - spread) for i in range(n)]


def _ages_full_range(n: int) -> List[int]:
    return _ages_spread(n, 0, 64)


def _build_census(label: str, zips: List[int], ages: List[int]) -> List[Employee]:
    """Cycle zips against ages — caller picks the count of each."""
    out: List[Employee] = []
    n = max(len(zips), len(ages))
    for i in range(n):
        out.append((zips[i % len(zips)], ages[i % len(ages)]))
    return out


# Anchor zip lists used across censuses
_CA_HIGH_5 = [90638, 91759, 90623, 90630, 90631]
_CA_MID_5 = [92301, 92368, 92070, 90140, 90205]
_CA_LOW_5 = [90085, 90099, 90311, 90671, 91382]
# Cross-state — same zips proven good in correctness gate
_FL_TX_OH_GA_PA_IN = [33101, 75201, 43215, 30303, 15201, 46201]


def _build_batch() -> List[BatchInput]:
    out: List[BatchInput] = []

    # 0 — all same metro (LA-area high-fanout zips), wide age spread
    out.append(BatchInput(
        0, "la-metro-spread",
        "50 employees from 5 LA-area high-fanout CA zips, ages 22–64 spread",
        _build_census("la-metro-spread", _CA_HIGH_5, _ages_spread(50)),
    ))

    # 1 — all same metro (mid-fanout cluster), tight ages (young workforce)
    out.append(BatchInput(
        1, "ca-mid-young",
        "50 employees from 5 mid-fanout CA zips, ages clustered 30–40",
        _build_census("ca-mid-young", _CA_MID_5, _ages_tight(50, center=35, spread=5)),
    ))

    # 2 — all same metro (low-fanout), wide age spread
    out.append(BatchInput(
        2, "ca-low-spread",
        "50 employees from 5 low-fanout CA zips, ages 22–64 spread",
        _build_census("ca-low-spread", _CA_LOW_5, _ages_spread(50)),
    ))

    # 3 — mixed within CA (all 3 strata), wide age spread
    out.append(BatchInput(
        3, "ca-mixed-strata",
        "50 employees across CA high+mid+low strata, ages 22–64 spread",
        _build_census("ca-mixed-strata", _CA_HIGH_5 + _CA_MID_5 + _CA_LOW_5, _ages_spread(50)),
    ))

    # 4 — mixed within CA, full age range (0–64)
    out.append(BatchInput(
        4, "ca-mixed-full-age",
        "50 employees across CA strata, ages 0–64 (includes minors)",
        _build_census("ca-mixed-full-age", _CA_HIGH_5 + _CA_MID_5 + _CA_LOW_5, _ages_full_range(50)),
    ))

    # 5 — mixed across states (no CA), spread ages
    out.append(BatchInput(
        5, "multi-state-no-ca",
        "50 employees from FL/TX/OH/GA/PA/IN, ages 22–64 spread",
        _build_census("multi-state-no-ca", _FL_TX_OH_GA_PA_IN, _ages_spread(50)),
    ))

    # 6 — mixed across states (CA + east), spread ages
    out.append(BatchInput(
        6, "multi-state-ca-east",
        "50 employees from CA high + FL/TX/OH/GA/PA/IN, ages 22–64",
        _build_census("multi-state-ca-east", _CA_HIGH_5 + _FL_TX_OH_GA_PA_IN, _ages_spread(50)),
    ))

    # 7 — single zip, many ages (stresses cells 4/6 partition-clustering reads
    #     — for cells 1/2/3/5 it's a tiny zip-set, fewest distinct keys)
    out.append(BatchInput(
        7, "single-zip-many-ages",
        "50 employees at zip 91759 (CA high-fanout), ages 0..63 step 1.3",
        [(91759, int(0 + (64 - 0) * i / 49)) for i in range(50)],
    ))

    # 8 — many zips × age cluster (stresses cells 1/2/3 unnest, 5 ANY)
    out.append(BatchInput(
        8, "many-zips-age-cluster",
        "50 employees from 25 distinct CA zips, ages all in 35±5",
        _build_census(
            "many-zips-age-cluster",
            _CA_HIGH_5 + _CA_MID_5 + _CA_LOW_5 + _CA_HIGH_5 + _CA_MID_5,
            _ages_tight(50, center=35, spread=5),
        ),
    ))

    # 9 — small edge case (5 employees) — sanity that fixed per-call overhead
    #     dominates here, vs. the larger censuses
    out.append(BatchInput(
        9, "tiny-5",
        "5 employees, mixed CA + cross-state, ages spread",
        [(91759, 21), (90671, 64), (90638, 0), (33101, 30), (75201, 55)],
    ))

    return out


BATCH_INPUTS: List[BatchInput] = _build_batch()
assert len(BATCH_INPUTS) == 10, len(BATCH_INPUTS)
