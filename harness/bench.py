"""Phase-5 benchmark runner.

Two modes — single-point and batch — run sequentially. Per cell, we PREPARE
once at session start, pre-warm with one untimed iteration per (cell, input)
pair, then loop iter_count times capturing per-iteration latency.

Timing precision:
  - `time.perf_counter_ns()` for nanosecond resolution.
  - `gc.disable()` around each inner loop (Python GC pauses can spike a
    single iteration into the millisecond range; disabling stops that).
  - `conn.autocommit = True` so each call is its own implicit txn — same
    access pattern as a stateless production endpoint.
  - Server-side prepared statements, so parse+plan is paid once at warm-up
    (queries.md§Timing-boundary explicitly puts statement preparation
    outside the timed region).

Cell ordering: outer loop iterates cells sequentially (cell 1's full
30-input × 100-iteration block before cell 2). plan.md§Phase-5 says "Run
back-to-back, not interleaved." Same principle within a mode minimizes
cache thrash between cells.

Outputs (under `results/`):
  - results/single_point.csv     — every per-iteration latency, single mode
  - results/batch.csv            — every per-iteration latency, batch mode
  - results/summary.md           — per-cell percentile tables
  - results/storage.md           — pg_total_relation_size per table
  - results/explain/             — EXPLAIN (ANALYZE, BUFFERS) per cell+input

Usage:
    python3 -m harness.bench                  # full run (defaults: 100 single, 50 batch)
    python3 -m harness.bench --quick          # smoke (5 single, 3 batch) for sanity
    python3 -m harness.bench --no-explain     # skip EXPLAIN capture
    python3 -m harness.bench --skip-bench     # only EXPLAIN + storage capture
"""

from __future__ import annotations

import argparse
import csv
import gc
import statistics
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Iterable, List, Sequence, Tuple

from .bench_inputs import (
    BATCH_INPUTS,
    PLAN_YEAR,
    SINGLE_POINT_INPUTS,
    BatchInput,
    SinglePointInput,
)
from .cells import CELLS, Cell, pg_prepare_all
from .db import pg_connect

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"
RESULTS_EXPLAIN = RESULTS / "explain"
SINGLE_CSV = RESULTS / "single_point.csv"
BATCH_CSV = RESULTS / "batch.csv"
SUMMARY_MD = RESULTS / "summary.md"
STORAGE_MD = RESULTS / "storage.md"

# Defaults; tunable via CLI flags. plan.md§Phase-5 budgets:
#   single: 100 iterations × 30 inputs × 4 cells (PG-only) = 12,000 timed calls
#   batch:  50 iterations × 10 inputs × 4 cells           = 2,000 timed calls
DEFAULT_SINGLE_ITERS = 100
DEFAULT_BATCH_ITERS = 50
QUICK_SINGLE_ITERS = 5
QUICK_BATCH_ITERS = 3


# ============================================================
# Timing primitives
# ============================================================

@contextmanager
def gc_off():
    """Disable Python GC for the duration; re-enable on exit even if the
    inner block raises. GC pauses can spike single-iteration timings, so
    we stop them across the hot loop."""
    was_enabled = gc.isenabled()
    gc.disable()
    try:
        yield
    finally:
        if was_enabled:
            gc.enable()


def percentiles(data: Sequence[int], qs: Iterable[float]) -> Dict[float, int]:
    """Linear-interpolation percentiles in ns. Returns {q: ns}."""
    if not data:
        return {q: 0 for q in qs}
    sd = sorted(data)
    n = len(sd)
    out: Dict[float, int] = {}
    for q in qs:
        if q <= 0:
            out[q] = sd[0]
            continue
        if q >= 1:
            out[q] = sd[-1]
            continue
        rank = q * (n - 1)
        lo = int(rank)
        hi = min(lo + 1, n - 1)
        frac = rank - lo
        out[q] = int(sd[lo] * (1 - frac) + sd[hi] * frac)
    return out


# ============================================================
# Bench loops
# ============================================================

def _active_cells() -> List[Cell]:
    """All cells whose engine handle we can produce — for now, PG only.
    Calls cell.single() once with a tiny input to detect NotImplementedError."""
    return [c for c in CELLS.values() if c.engine == "pg"]


def run_single_point(conn, iters: int, csv_path: Path) -> List[dict]:
    """Run the single-point bench. Returns a list of per-iteration records
    and writes the same to csv_path."""
    cells = _active_cells()
    print(f"[single-point] cells={[c.name for c in cells]} "
          f"inputs={len(SINGLE_POINT_INPUTS)} iters={iters}")

    # Pre-warm: one untimed call per (cell, input). Warms PG buffer cache,
    # the OS page cache, and any per-input plan-cache state.
    print("[single-point] pre-warming ...")
    for cell in cells:
        for sp in SINGLE_POINT_INPUTS:
            _ = cell.single(conn, sp.zip_code, PLAN_YEAR, sp.age)

    records: List[dict] = []
    for cell in cells:
        print(f"[single-point] cell={cell.name} ...", end="", flush=True)
        cell_start = time.perf_counter()
        for sp in SINGLE_POINT_INPUTS:
            with gc_off():
                for it in range(iters):
                    t0 = time.perf_counter_ns()
                    rows = cell.single(conn, sp.zip_code, PLAN_YEAR, sp.age)
                    t1 = time.perf_counter_ns()
                    records.append({
                        "mode": "single",
                        "cell_name": cell.name,
                        "input_id": sp.input_id,
                        "zip_code": sp.zip_code,
                        "plan_year": PLAN_YEAR,
                        "age": sp.age,
                        "bucket": sp.bucket,
                        "iteration": it,
                        "elapsed_ns": t1 - t0,
                        "n_rows": len(rows),
                    })
        cell_elapsed = time.perf_counter() - cell_start
        print(f" {cell_elapsed:.2f}s ({len(SINGLE_POINT_INPUTS)*iters} calls)")

    csv_path.parent.mkdir(parents=True, exist_ok=True)
    with csv_path.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(records[0].keys()))
        w.writeheader()
        w.writerows(records)
    print(f"[single-point] wrote {len(records)} rows -> {csv_path.relative_to(ROOT)}")
    return records


def run_batch(conn, iters: int, csv_path: Path) -> List[dict]:
    """Run the batch bench. Same shape as run_single_point but per-census."""
    cells = _active_cells()
    print(f"[batch] cells={[c.name for c in cells]} "
          f"inputs={len(BATCH_INPUTS)} iters={iters}")

    print("[batch] pre-warming ...")
    for cell in cells:
        for bi in BATCH_INPUTS:
            _ = cell.batch(conn, PLAN_YEAR, bi.employees)

    records: List[dict] = []
    for cell in cells:
        print(f"[batch] cell={cell.name} ...", end="", flush=True)
        cell_start = time.perf_counter()
        for bi in BATCH_INPUTS:
            with gc_off():
                for it in range(iters):
                    t0 = time.perf_counter_ns()
                    slots = cell.batch(conn, PLAN_YEAR, bi.employees)
                    t1 = time.perf_counter_ns()
                    n_rows_total = sum(len(s) for s in slots)
                    n_slots_nonempty = sum(1 for s in slots if s)
                    records.append({
                        "mode": "batch",
                        "cell_name": cell.name,
                        "census_id": bi.census_id,
                        "label": bi.label,
                        "n_employees": len(bi.employees),
                        "iteration": it,
                        "elapsed_ns": t1 - t0,
                        "n_rows_total": n_rows_total,
                        "n_slots_nonempty": n_slots_nonempty,
                    })
        cell_elapsed = time.perf_counter() - cell_start
        print(f" {cell_elapsed:.2f}s ({len(BATCH_INPUTS)*iters} calls)")

    csv_path.parent.mkdir(parents=True, exist_ok=True)
    with csv_path.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(records[0].keys()))
        w.writeheader()
        w.writerows(records)
    print(f"[batch] wrote {len(records)} rows -> {csv_path.relative_to(ROOT)}")
    return records


# ============================================================
# Summary tables
# ============================================================

def _fmt_ns(ns: float) -> str:
    """Render ns as the most readable scale."""
    if ns < 1_000:
        return f"{ns:.0f}ns"
    if ns < 1_000_000:
        return f"{ns/1_000:.1f}µs"
    if ns < 1_000_000_000:
        return f"{ns/1_000_000:.2f}ms"
    return f"{ns/1_000_000_000:.2f}s"


def _summarize(records: List[dict], group_keys: Tuple[str, ...]) -> List[dict]:
    """Group records by `group_keys`, compute p50/p95/p99/mean/stddev/count."""
    by_group: Dict[Tuple, List[int]] = {}
    for r in records:
        key = tuple(r[k] for k in group_keys)
        by_group.setdefault(key, []).append(r["elapsed_ns"])

    rows: List[dict] = []
    for key, samples in sorted(by_group.items()):
        ps = percentiles(samples, [0.5, 0.95, 0.99])
        rows.append({
            **dict(zip(group_keys, key)),
            "n": len(samples),
            "mean_ns": int(statistics.fmean(samples)),
            "stddev_ns": int(statistics.pstdev(samples)) if len(samples) > 1 else 0,
            "p50_ns": ps[0.5],
            "p95_ns": ps[0.95],
            "p99_ns": ps[0.99],
            "min_ns": min(samples),
            "max_ns": max(samples),
        })
    return rows


def _render_summary_table(rows: List[dict], group_keys: Tuple[str, ...]) -> str:
    if not rows:
        return "_no data_\n"
    cols = list(group_keys) + ["n", "mean", "stddev", "p50", "p95", "p99", "min", "max"]
    out = ["| " + " | ".join(cols) + " |"]
    out.append("|" + "|".join("---" for _ in cols) + "|")
    for r in rows:
        cells: List[str] = []
        for k in group_keys:
            cells.append(str(r[k]))
        cells.append(str(r["n"]))
        cells.append(_fmt_ns(r["mean_ns"]))
        cells.append(_fmt_ns(r["stddev_ns"]))
        cells.append(_fmt_ns(r["p50_ns"]))
        cells.append(_fmt_ns(r["p95_ns"]))
        cells.append(_fmt_ns(r["p99_ns"]))
        cells.append(_fmt_ns(r["min_ns"]))
        cells.append(_fmt_ns(r["max_ns"]))
        out.append("| " + " | ".join(cells) + " |")
    return "\n".join(out) + "\n"


def write_summary(
    single_records: List[dict],
    batch_records: List[dict],
    md_path: Path,
) -> None:
    sections: List[str] = ["# Phase-5 benchmark summary\n"]
    sections.append("Per-cell, per-input latency. All times in ns.\n")
    sections.append("Active engine: PG. Cassandra cells (4, 6) pending phase 3.\n")

    # Per-cell rollup (across all inputs)
    sections.append("\n## Single-point — per cell\n")
    sections.append(_render_summary_table(
        _summarize(single_records, ("cell_name",)),
        ("cell_name",),
    ))
    sections.append("\n## Single-point — per cell × fanout bucket\n")
    sections.append(_render_summary_table(
        _summarize(single_records, ("cell_name", "bucket")),
        ("cell_name", "bucket"),
    ))

    sections.append("\n## Batch — per cell\n")
    if batch_records:
        sections.append(_render_summary_table(
            _summarize(batch_records, ("cell_name",)),
            ("cell_name",),
        ))
        sections.append("\n## Batch — per cell × census\n")
        sections.append(_render_summary_table(
            _summarize(batch_records, ("cell_name", "label")),
            ("cell_name", "label"),
        ))

        # Per-employee throughput (batch latency / n_employees)
        sections.append("\n## Batch — per-employee throughput (ns / quoted employee)\n")
        sections.append("Plan.md asks for ms/quoted_employee; reported here in ns for "
                        "comparability with single-point. Divide by 1e6 for ms.\n\n")
        per_emp: List[dict] = []
        by_cell_label: Dict[Tuple[str, str, int], List[float]] = {}
        for r in batch_records:
            key = (r["cell_name"], r["label"], r["n_employees"])
            by_cell_label.setdefault(key, []).append(r["elapsed_ns"] / r["n_employees"])
        cols = ["cell_name", "label", "n_emps", "n", "mean", "stddev", "p50", "p95", "p99"]
        per_emp_table = ["| " + " | ".join(cols) + " |",
                         "|" + "|".join("---" for _ in cols) + "|"]
        for (cell_name, label, n_emps), samples in sorted(by_cell_label.items()):
            ps = percentiles([int(x) for x in samples], [0.5, 0.95, 0.99])
            mean_ns = statistics.fmean(samples)
            stddev_ns = statistics.pstdev(samples) if len(samples) > 1 else 0.0
            per_emp_table.append("| " + " | ".join([
                cell_name, label, str(n_emps), str(len(samples)),
                _fmt_ns(mean_ns), _fmt_ns(stddev_ns),
                _fmt_ns(ps[0.5]), _fmt_ns(ps[0.95]), _fmt_ns(ps[0.99]),
            ]) + " |")
        sections.append("\n".join(per_emp_table) + "\n")

    md_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.write_text("\n".join(sections))
    print(f"[summary] wrote -> {md_path.relative_to(ROOT)}")


# ============================================================
# EXPLAIN + storage capture
# ============================================================

def capture_explain(conn, out_dir: Path) -> None:
    """EXPLAIN (ANALYZE, BUFFERS, FORMAT TEXT) for cells 1, 2, 3, 5 on a
    handful of representative inputs per mode. Cell 5 needs the column
    name interpolated (same as the live query).

    Notes: EXPLAIN runs on the un-prepared SQL bodies (Postgres can EXPLAIN
    a prepared statement via `EXPLAIN EXECUTE`, but the plan it shows is
    the generic plan — useful but doesn't include actual buffer counts
    unless ANALYZE is also passed). We use `EXPLAIN (ANALYZE, BUFFERS)`
    on the SQL with literal parameters substituted client-side, which
    gives the actual plan + buffers Postgres used."""
    out_dir.mkdir(parents=True, exist_ok=True)

    sp_picks = [SINGLE_POINT_INPUTS[i] for i in (0, 14, 22)]   # high, mid, low
    bt_picks = [BATCH_INPUTS[3], BATCH_INPUTS[8]]              # mixed strata, many-zips

    def _explain(label: str, sql: str, params: Tuple) -> None:
        path = out_dir / f"{label}.txt"
        with conn.cursor() as cur:
            cur.execute(f"EXPLAIN (ANALYZE, BUFFERS) {sql}", params)
            lines = ["-- " + label,
                     "-- params: " + repr(params),
                     "-- SQL:",
                     sql,
                     "-- plan:"]
            lines.extend(row[0] for row in cur.fetchall())
        path.write_text("\n".join(lines))

    # SQL bodies (verbatim from cells.py, sans `PREPARE … AS` and `$N` → `%s`).
    # Defined inline so we don't have to round-trip the prepared shape.
    SQL_C1S = """SELECT pl.id AS plan_id, pr.age_21 * ac.factor AS premium
FROM cdc_plans pl
JOIN cdc_pricings pr ON pl.id = pr.plan_id AND pl.year = pr.year
JOIN cdc_zip_counties zc ON pr.rating_area_id = zc.rating_area_id AND pr.year = zc.year
JOIN cdc_service_area_zip_counties sa
  ON pl.service_area_id = sa.service_area_id
 AND zc.county_id = sa.county_id
 AND zc.zip_code_id = sa.zip_code_id
 AND pl.year = sa.year
JOIN age_curve ac ON ac.state = pl.state AND ac.age = %s
WHERE pl.year = %s AND zc.zip_code_id = %s
  AND pl.is_active = true AND pl.actively_marketed = true AND length(pl.id) = 14"""

    SQL_C2S = """SELECT p.plan_id, p.base_premium * ac.factor AS premium
FROM sf_plan_pricing_zip p
JOIN age_curve ac ON ac.state = p.state_code AND ac.age = %s
WHERE p.zip_code = %s AND p.plan_year = %s"""

    SQL_C3S = """SELECT plan_id, base_premium FROM plan_pricing_row_per_age
WHERE zip_code = %s AND plan_year = %s AND age = %s"""

    SQL_C1B = """SELECT q.zip, q.age, pl.id, pr.age_21 * ac.factor
FROM unnest(%s::int[], %s::int[]) AS q(zip, age)
JOIN cdc_zip_counties zc ON zc.zip_code_id = q.zip AND zc.year = %s
JOIN cdc_service_area_zip_counties sa
  ON sa.zip_code_id = q.zip AND sa.county_id = zc.county_id AND sa.year = %s
JOIN cdc_plans pl ON pl.service_area_id = sa.service_area_id AND pl.year = %s
  AND pl.is_active = true AND pl.actively_marketed = true AND length(pl.id) = 14
JOIN cdc_pricings pr ON pr.plan_id = pl.id AND pr.year = %s AND pr.rating_area_id = zc.rating_area_id
JOIN age_curve ac ON ac.state = pl.state AND ac.age = q.age"""

    SQL_C2B = """SELECT p.zip_code, q.age, p.plan_id, p.base_premium * ac.factor
FROM unnest(%s::int[], %s::int[]) AS q(zip, age)
JOIN sf_plan_pricing_zip p ON p.zip_code = q.zip AND p.plan_year = %s
JOIN age_curve ac ON ac.state = p.state_code AND ac.age = q.age"""

    SQL_C3B = """SELECT p.zip_code, p.age, p.plan_id, p.base_premium
FROM unnest(%s::int[], %s::int[]) AS q(zip, age)
JOIN plan_pricing_row_per_age p ON p.zip_code = q.zip AND p.age = q.age
WHERE p.plan_year = %s"""

    print(f"[explain] capturing for {len(sp_picks)} single-point + "
          f"{len(bt_picks)} batch inputs ...")

    # Cell 5 (single + batch) shares the CASE-pivot shape — one EXPLAIN
    # SQL per mode, matching the live prepared statements.
    from .cells import _build_case_expr
    case_expr_single = _build_case_expr("%s", "plan_pricing_col_per_age")
    sql_c5s = f"""SELECT plan_id,
       {case_expr_single} AS premium
FROM plan_pricing_col_per_age
WHERE zip_code = %s AND plan_year = %s"""
    case_expr_batch = _build_case_expr("q.age", "p")
    sql_c5b = f"""SELECT p.zip_code, q.age, p.plan_id,
       {case_expr_batch} AS premium
FROM unnest(%s::int[], %s::int[]) AS q(zip, age)
JOIN plan_pricing_col_per_age p
  ON p.zip_code = q.zip AND p.plan_year = %s"""

    for sp in sp_picks:
        _explain(f"cell_1_single_input{sp.input_id}_zip{sp.zip_code}_age{sp.age}",
                 SQL_C1S, (sp.age, PLAN_YEAR, sp.zip_code))
        _explain(f"cell_2_single_input{sp.input_id}_zip{sp.zip_code}_age{sp.age}",
                 SQL_C2S, (sp.age, sp.zip_code, PLAN_YEAR))
        _explain(f"cell_3_single_input{sp.input_id}_zip{sp.zip_code}_age{sp.age}",
                 SQL_C3S, (sp.zip_code, PLAN_YEAR, sp.age))
        _explain(f"cell_5_single_input{sp.input_id}_zip{sp.zip_code}_age{sp.age}",
                 sql_c5s, (sp.age, sp.zip_code, PLAN_YEAR))

    for bi in bt_picks:
        zips = [z for (z, _) in bi.employees]
        ages = [a for (_, a) in bi.employees]
        _explain(f"cell_1_batch_census{bi.census_id}_{bi.label}",
                 SQL_C1B, (zips, ages, PLAN_YEAR, PLAN_YEAR, PLAN_YEAR, PLAN_YEAR))
        _explain(f"cell_2_batch_census{bi.census_id}_{bi.label}",
                 SQL_C2B, (zips, ages, PLAN_YEAR))
        _explain(f"cell_3_batch_census{bi.census_id}_{bi.label}",
                 SQL_C3B, (zips, ages, PLAN_YEAR))
        _explain(f"cell_5_batch_census{bi.census_id}_{bi.label}",
                 sql_c5b, (zips, ages, PLAN_YEAR))

    print(f"[explain] -> {out_dir.relative_to(ROOT)}/")


def capture_storage(conn, md_path: Path) -> None:
    """pg_total_relation_size + heap/index split for every benchmarked table."""
    tables = [
        ("age_curve", "shared / cells 1+2"),
        ("cdc_plans", "cell 1"),
        ("cdc_pricings", "cell 1"),
        ("cdc_zip_counties", "cell 1"),
        ("cdc_service_area_zip_counties", "cell 1"),
        ("sf_plan_pricing_zip", "cell 2"),
        ("plan_pricing_row_per_age", "cell 3"),
        ("plan_pricing_col_per_age", "cell 5"),
    ]
    rows: List[dict] = []
    with conn.cursor() as cur:
        for tbl, label in tables:
            cur.execute(
                """
                SELECT
                  reltuples::bigint AS approx_rows,
                  pg_relation_size(c.oid) AS heap_bytes,
                  pg_indexes_size(c.oid) AS idx_bytes,
                  pg_total_relation_size(c.oid) AS total_bytes
                FROM pg_class c
                WHERE c.relname = %s
                """,
                (tbl,),
            )
            r = cur.fetchone()
            if r is None:
                rows.append({"table": tbl, "label": label, "approx_rows": 0,
                             "heap_bytes": 0, "idx_bytes": 0, "total_bytes": 0})
                continue
            rows.append({
                "table": tbl, "label": label,
                "approx_rows": int(r[0]),
                "heap_bytes": int(r[1]),
                "idx_bytes": int(r[2]),
                "total_bytes": int(r[3]),
            })

    def _size(b: int) -> str:
        units = [("B", 1), ("KB", 1024), ("MB", 1024**2), ("GB", 1024**3)]
        for u, _ in reversed(units):
            v = b / dict(units)[u]
            if v >= 1 or u == "B":
                return f"{v:.1f}{u}" if u != "B" else f"{b}B"
        return f"{b}B"

    md = ["# Storage snapshot — phase 5\n",
          "Captured via `pg_relation_size` / `pg_indexes_size` / "
          "`pg_total_relation_size`. `approx_rows` from `pg_class.reltuples` "
          "(planner's estimate, refreshed by ANALYZE).\n",
          "\n| table | role | approx_rows | heap | indexes | total |",
          "|---|---|---:|---:|---:|---:|"]
    for r in rows:
        md.append(
            f"| `{r['table']}` | {r['label']} | {r['approx_rows']:,} | "
            f"{_size(r['heap_bytes'])} | {_size(r['idx_bytes'])} | "
            f"{_size(r['total_bytes'])} |"
        )
    md_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.write_text("\n".join(md) + "\n")
    print(f"[storage] -> {md_path.relative_to(ROOT)}")


# ============================================================
# CLI
# ============================================================

def main(argv: List[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--single-iters", type=int, default=DEFAULT_SINGLE_ITERS)
    ap.add_argument("--batch-iters", type=int, default=DEFAULT_BATCH_ITERS)
    ap.add_argument("--quick", action="store_true",
                    help=f"quick run: {QUICK_SINGLE_ITERS} single / {QUICK_BATCH_ITERS} batch iterations")
    ap.add_argument("--no-explain", action="store_true")
    ap.add_argument("--no-storage", action="store_true")
    ap.add_argument("--skip-bench", action="store_true",
                    help="skip the bench loops; only EXPLAIN + storage")
    args = ap.parse_args(argv)

    if args.quick:
        args.single_iters = QUICK_SINGLE_ITERS
        args.batch_iters = QUICK_BATCH_ITERS

    RESULTS.mkdir(parents=True, exist_ok=True)

    with pg_connect() as conn:
        conn.autocommit = True
        pg_prepare_all(conn)

        single_records: List[dict] = []
        batch_records: List[dict] = []

        if not args.skip_bench:
            single_records = run_single_point(conn, args.single_iters, SINGLE_CSV)
            batch_records = run_batch(conn, args.batch_iters, BATCH_CSV)
            write_summary(single_records, batch_records, SUMMARY_MD)

        if not args.no_storage:
            capture_storage(conn, STORAGE_MD)

        if not args.no_explain:
            capture_explain(conn, RESULTS_EXPLAIN)

    print("\nDone.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
