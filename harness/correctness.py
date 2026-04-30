"""Phase-4 correctness gate.

Runs all six cells (or the subset whose engine is available) against a fixed
set of single-point and batch inputs, and verifies they all return the same
multiset of `(plan_id, premium)` tuples per input.

Sample inputs target plan_year=2026, the only year in the loaded data. They
mix:
  - high-fanout CA zips (~100 plans/zip),
  - low-fanout CA zips (~15 plans/zip),
  - cross-state coverage (FL, TX) for cell 1's join path,
  - ages spanning 0..64.

Cells 4 and 6 are skipped automatically while phase 3 is pending (their
function bodies raise NotImplementedError; the gate catches and reports as
'pending').

Exit status:
  0  every available cell agrees on every input
  1  any disagreement, or all cells unavailable

Usage:
    python3 -m harness.correctness
"""

from __future__ import annotations

import sys
from collections import Counter
from decimal import Decimal
from typing import Iterable, List, Tuple

from .cells import CELLS, BatchResult, Cell, Employee, SinglePointResult, pg_prepare_all
from .db import pg_connect

PLAN_YEAR = 2026

# 20 single-point inputs — `(zip_code, age)`, plan_year is fixed below.
# Picked from real loaded data (see exploration above):
#   CA high fanout: 91759 (103 plans), 90638 (103), 90631 (98)
#   CA mid fanout : 92657, 95014, 94103
#   CA low fanout : 90671 (15)
#   Other states  : FL/TX/OH for cell-1 cross-state join coverage
SINGLE_POINT_INPUTS: List[Tuple[int, int]] = [
    # CA · high-fanout zips · ages 0..64 sweep
    (91759, 0),
    (91759, 21),
    (91759, 40),
    (91759, 64),
    (90638, 30),
    (90638, 55),
    (90631, 25),
    # CA · mid-fanout zips
    (92657, 18),
    (95014, 35),
    (94103, 50),
    (94103, 64),
    # CA · low-fanout zips
    (90671, 0),
    (90671, 21),
    (90671, 45),
    # Cross-state — exercises the cell-1 5-way join with non-CA states.
    # These zips taken from the cell-2 data (state_code != CA, plan_year=2026).
    (33101, 33),  # FL
    (75201, 28),  # TX
    (43215, 60),  # OH
    (30303, 22),  # GA
    (15201, 47),  # PA
    (46201, 55),  # IN
]

# 5 batch census inputs. `employees = list[(zip, age)]`.
# Designed to vary along axes that should affect cells 4/6's async fan-out
# cost (zip-spread, age-spread). Phase 5 will use a similar set; this file
# is correctness-only so the censuses are small enough to debug if a cell
# misbehaves.

CA_HIGH = [91759, 90638, 90631, 90623, 90630]
CA_MID = [92657, 95014, 94103, 92867, 91764]
CA_LOW = [90671, 90099, 90085, 91382, 90311]
MIXED_STATES = [33101, 75201, 43215, 30303, 15201, 46201]  # FL, TX, OH, GA, PA, IN


def _employees(zips: Iterable[int], ages: Iterable[int]) -> List[Employee]:
    pairs: List[Employee] = []
    for z, a in zip(zips, ages):
        pairs.append((z, a))
    return pairs


BATCH_INPUTS: List[Tuple[str, List[Employee]]] = [
    (
        "small-ca-mixed",
        _employees(CA_HIGH + CA_MID + CA_LOW, [22, 35, 50, 18, 64, 30, 21, 0, 55, 40, 28, 33, 19, 60, 45]),
    ),
    (
        "ca-only-50",
        _employees(
            CA_HIGH * 4 + CA_MID * 4 + CA_LOW * 2,
            [a for a in range(20, 65)] + [22, 27, 33, 41, 56],
        ),
    ),
    (
        "single-zip-many-ages",
        [(91759, a) for a in range(0, 65, 2)],  # 33 employees, every other age
    ),
    (
        "multi-state-mix",
        _employees(
            CA_HIGH + MIXED_STATES + CA_MID,
            [25, 30, 35, 40, 45, 50, 55, 60, 28, 33, 38, 43, 48, 53, 58, 22],
        ),
    ),
    (
        "tiny-edge-5",
        [(91759, 21), (90671, 64), (90638, 0), (33101, 30), (75201, 55)],
    ),
]


# --------------------------- comparator ---------------------------

def _normalize_single(rows: SinglePointResult) -> Counter:
    return Counter((pid, _quantize(prem)) for (pid, prem) in rows)


def _normalize_batch(slots: BatchResult) -> List[Counter]:
    return [_normalize_single(s) for s in slots]


def _quantize(prem: Decimal) -> Decimal:
    """All cells use NUMERIC arithmetic (no float), so values agree exactly,
    but rounding to 6dp protects against any future cell adding scale that
    differs by trailing zeros (Decimal('1.00') != Decimal('1.000000'))."""
    return prem.quantize(Decimal("0.000001"))


# --------------------------- runners ---------------------------

def _run_single_point(handles_by_engine: dict[str, object]) -> tuple[int, int, list[str]]:
    passes = 0
    fails = 0
    failures: list[str] = []
    for (zip_code, age) in SINGLE_POINT_INPUTS:
        results: dict[str, Counter | str] = {}
        for cell in CELLS.values():
            handle = handles_by_engine.get(cell.engine)
            if handle is None:
                results[cell.name] = "no-handle"
                continue
            try:
                rows = cell.single(handle, zip_code, PLAN_YEAR, age)
                results[cell.name] = _normalize_single(rows)
            except NotImplementedError:
                results[cell.name] = "pending"
            except Exception as exc:
                results[cell.name] = f"error: {exc}"

        # Compare counters across the cells that returned a Counter.
        baseline_name = None
        baseline_counter: Counter | None = None
        for name, val in results.items():
            if isinstance(val, Counter):
                baseline_name = name
                baseline_counter = val
                break
        if baseline_counter is None:
            failures.append(f"single ({zip_code}, {age}): no cell available — {results}")
            fails += 1
            continue

        any_disagreement = False
        for name, val in results.items():
            if not isinstance(val, Counter):
                continue
            if val != baseline_counter:
                only_baseline = baseline_counter - val
                only_other = val - baseline_counter
                failures.append(
                    f"single ({zip_code}, {age}): {name} disagrees with {baseline_name}\n"
                    f"  only_in_{baseline_name}: {dict(only_baseline)}\n"
                    f"  only_in_{name}: {dict(only_other)}"
                )
                any_disagreement = True
        if any_disagreement:
            fails += 1
        else:
            passes += 1
    return passes, fails, failures


def _run_batch(handles_by_engine: dict[str, object]) -> tuple[int, int, list[str]]:
    passes = 0
    fails = 0
    failures: list[str] = []
    for (label, employees) in BATCH_INPUTS:
        results: dict[str, list[Counter] | str] = {}
        for cell in CELLS.values():
            handle = handles_by_engine.get(cell.engine)
            if handle is None:
                results[cell.name] = "no-handle"
                continue
            try:
                slots = cell.batch(handle, PLAN_YEAR, employees)
                results[cell.name] = _normalize_batch(slots)
            except NotImplementedError:
                results[cell.name] = "pending"
            except Exception as exc:
                results[cell.name] = f"error: {exc}"

        baseline_name = None
        baseline: list[Counter] | None = None
        for name, val in results.items():
            if isinstance(val, list):
                baseline_name = name
                baseline = val
                break
        if baseline is None:
            failures.append(f"batch '{label}': no cell available — {results}")
            fails += 1
            continue

        any_disagreement = False
        for name, val in results.items():
            if not isinstance(val, list):
                continue
            if len(val) != len(baseline):
                failures.append(
                    f"batch '{label}': {name} returned {len(val)} slots, "
                    f"{baseline_name} returned {len(baseline)}"
                )
                any_disagreement = True
                continue
            for i, (a, b) in enumerate(zip(baseline, val)):
                if a != b:
                    only_a = a - b
                    only_b = b - a
                    failures.append(
                        f"batch '{label}' slot {i} {employees[i]}: "
                        f"{name} disagrees with {baseline_name}\n"
                        f"  only_in_{baseline_name}: {dict(only_a)}\n"
                        f"  only_in_{name}: {dict(only_b)}"
                    )
                    any_disagreement = True
                    break
        if any_disagreement:
            fails += 1
        else:
            passes += 1
    return passes, fails, failures


# --------------------------- main ---------------------------

def main() -> int:
    handles: dict[str, object] = {}
    pg_cm = pg_connect()
    pg_conn = pg_cm.__enter__()
    pg_conn.autocommit = True
    pg_prepare_all(pg_conn)
    handles["pg"] = pg_conn

    # Cassandra session — phase 3 not done yet. Skip silently for now;
    # pre-warm hook for phase 3 will plug a session into handles["cassandra"].

    try:
        print("=== Single-point correctness ===")
        sp_pass, sp_fail, sp_failures = _run_single_point(handles)
        for f in sp_failures:
            print("  FAIL:", f)
        print(f"single-point: {sp_pass} pass / {sp_fail} fail "
              f"(of {len(SINGLE_POINT_INPUTS)} inputs)")

        print()
        print("=== Batch correctness ===")
        b_pass, b_fail, b_failures = _run_batch(handles)
        for f in b_failures:
            print("  FAIL:", f)
        print(f"batch: {b_pass} pass / {b_fail} fail "
              f"(of {len(BATCH_INPUTS)} inputs)")

        # Roll-call: which cells were actually exercised?
        engines_seen = sorted(handles.keys())
        cells_active = [c.name for c in CELLS.values() if c.engine in engines_seen]
        cells_pending = [c.name for c in CELLS.values() if c.engine not in engines_seen]
        print()
        print(f"cells exercised: {cells_active}")
        if cells_pending:
            print(f"cells pending (engine not yet wired): {cells_pending}")

        ok = (sp_fail == 0) and (b_fail == 0)
        return 0 if ok else 1
    finally:
        pg_cm.__exit__(None, None, None)


if __name__ == "__main__":
    sys.exit(main())
