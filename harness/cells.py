"""Twelve query implementations — one (single-point, batch) pair per cell.

The SQL/CQL is verbatim from `final-project/queries.md`, rewritten to use
PostgreSQL positional `$N` parameters so the queries can be `PREPARE`d at
session start and `EXECUTE`d in the hot loop.

queries.md§Timing-boundary explicitly puts statement preparation **outside**
the timed region. We honor that with explicit `PREPARE` once per
connection. Each cell's `prepare(handle)` issues the PREPAREs; `single()` /
`batch()` issue `EXECUTE`. For benchmarking, this means the timed call
pays only:

  - psycopg2 client-side mogrify of `EXECUTE name(...)` (small),
  - server parse of the short EXECUTE wrapper,
  - plan-cache lookup,
  - actual execution + result transport,
  - Python deserialization,
  - client-side bucket/reassembly (batch only).

Cells 4 and 6 (Cassandra) are still stubbed pending phase 3 — function
shapes match so phase-5 bench harness can iterate over `CELLS` uniformly.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal
from typing import Callable, List, Tuple

ZipCode = int
Year = int
Age = int
PlanId = str
Premium = Decimal

SinglePointResult = List[Tuple[PlanId, Premium]]
BatchResult = List[SinglePointResult]
Employee = Tuple[ZipCode, Age]

AGE_MIN, AGE_MAX = 0, 64


def _validate_age(age: int) -> int:
    if not isinstance(age, int) or not AGE_MIN <= age <= AGE_MAX:
        raise ValueError(f"age must be int in [{AGE_MIN}, {AGE_MAX}], got {age!r}")
    return age


# ============================================================
# Cell 1 — PG normalized (5-way join, age_curve in SQL)
# ============================================================

PREPARE_CELL_1_SINGLE = """
PREPARE cell_1_single (int, int, int) AS
SELECT pl.id AS plan_id,
       pr.age_21 * ac.factor AS premium
FROM cdc_plans pl
JOIN cdc_pricings pr
  ON pl.id = pr.plan_id AND pl.year = pr.year
JOIN cdc_zip_counties zc
  ON pr.rating_area_id = zc.rating_area_id AND pr.year = zc.year
JOIN cdc_service_area_zip_counties sa
  ON pl.service_area_id = sa.service_area_id
 AND zc.county_id = sa.county_id
 AND zc.zip_code_id = sa.zip_code_id
 AND pl.year = sa.year
JOIN age_curve ac
  ON ac.state = pl.state AND ac.age = $3
WHERE pl.year = $2
  AND zc.zip_code_id = $1
  AND pl.is_active = true
  AND pl.actively_marketed = true
  AND length(pl.id) = 14
"""

PREPARE_CELL_1_BATCH = """
PREPARE cell_1_batch (int[], int[], int) AS
SELECT q.zip AS zip_code,
       q.age AS employee_age,
       pl.id AS plan_id,
       pr.age_21 * ac.factor AS premium
FROM unnest($1::int[], $2::int[]) AS q(zip, age)
JOIN cdc_zip_counties zc
  ON zc.zip_code_id = q.zip AND zc.year = $3
JOIN cdc_service_area_zip_counties sa
  ON sa.zip_code_id = q.zip
 AND sa.county_id = zc.county_id
 AND sa.year = $3
JOIN cdc_plans pl
  ON pl.service_area_id = sa.service_area_id
 AND pl.year = $3
 AND pl.is_active = true
 AND pl.actively_marketed = true
 AND length(pl.id) = 14
JOIN cdc_pricings pr
  ON pr.plan_id = pl.id
 AND pr.year = $3
 AND pr.rating_area_id = zc.rating_area_id
JOIN age_curve ac
  ON ac.state = pl.state AND ac.age = q.age
"""

EXEC_CELL_1_SINGLE = "EXECUTE cell_1_single (%s, %s, %s)"
EXEC_CELL_1_BATCH = "EXECUTE cell_1_batch (%s, %s, %s)"


# ============================================================
# Cell 2 — PG denormalized (sf_plan_pricing_zip + age_curve)
# ============================================================

PREPARE_CELL_2_SINGLE = """
PREPARE cell_2_single (int, int, int) AS
SELECT p.plan_id,
       p.base_premium * ac.factor AS premium
FROM sf_plan_pricing_zip p
JOIN age_curve ac
  ON ac.state = p.state_code AND ac.age = $3
WHERE p.zip_code = $1
  AND p.plan_year = $2
"""

PREPARE_CELL_2_BATCH = """
PREPARE cell_2_batch (int[], int[], int) AS
SELECT p.zip_code,
       q.age AS employee_age,
       p.plan_id,
       p.base_premium * ac.factor AS premium
FROM unnest($1::int[], $2::int[]) AS q(zip, age)
JOIN sf_plan_pricing_zip p
  ON p.zip_code = q.zip
 AND p.plan_year = $3
JOIN age_curve ac
  ON ac.state = p.state_code
 AND ac.age = q.age
"""

EXEC_CELL_2_SINGLE = "EXECUTE cell_2_single (%s, %s, %s)"
EXEC_CELL_2_BATCH = "EXECUTE cell_2_batch (%s, %s, %s)"


# ============================================================
# Cell 3 — PG row-per-age (PK btree seek)
# ============================================================

PREPARE_CELL_3_SINGLE = """
PREPARE cell_3_single (int, int, int) AS
SELECT plan_id, base_premium
FROM plan_pricing_row_per_age
WHERE zip_code = $1 AND plan_year = $2 AND age = $3
"""

PREPARE_CELL_3_BATCH = """
PREPARE cell_3_batch (int[], int[], int) AS
SELECT p.zip_code, p.age, p.plan_id, p.base_premium
FROM unnest($1::int[], $2::int[]) AS q(zip, age)
JOIN plan_pricing_row_per_age p
  ON p.zip_code = q.zip AND p.age = q.age
WHERE p.plan_year = $3
"""

EXEC_CELL_3_SINGLE = "EXECUTE cell_3_single (%s, %s, %s)"
EXEC_CELL_3_BATCH = "EXECUTE cell_3_batch (%s, %s, %s)"


# ============================================================
# Cell 5 — PG col-per-age
# ============================================================
# `age_N` is a column name — can't be a bind parameter. Both access
# patterns share one strategy: a 65-arm CASE on the bindable age value
# pivots the right column at projection time.
#
# Using the same SQL shape for single-point and batch keeps the cell-5
# story uniform — one prepared statement, one query plan to read in
# EXPLAIN, one comparison point against cell 6 (Cassandra). The batch form
# replaced an earlier "group by age, one query per distinct age"
# implementation that paid N×roundtrip overhead and lost to cell 2 in
# batch mode. Per-row CASE eval is pure projection-time CPU work —
# branch-predicted, sub-microsecond per row. Heap I/O is unchanged (PG
# reads all 65 columns off disk anyway — they're all in the same row).
#
# This is a SQL-engine trick: Cassandra (cell 6) cannot express CASE over
# arbitrary clustering columns in CQL, so its batch path stays on the
# per-call (async fan-out) strategy. That asymmetry is a writeup finding —
# the wide-row layout is rescuable in PG, fragile in Cassandra.


def _build_case_expr(age_expr: str, table_alias: str = "p") -> str:
    arms = "\n    ".join(
        f"WHEN {a} THEN {table_alias}.age_{a}"
        for a in range(AGE_MIN, AGE_MAX + 1)
    )
    return f"CASE {age_expr}\n    {arms}\n  END"


PREPARE_CELL_5_SINGLE = f"""
PREPARE cell_5_single (int, int, int) AS
SELECT plan_id,
       {_build_case_expr("$3", "plan_pricing_col_per_age")} AS premium
FROM plan_pricing_col_per_age
WHERE zip_code = $1 AND plan_year = $2
"""

PREPARE_CELL_5_BATCH = f"""
PREPARE cell_5_batch (int[], int[], int) AS
SELECT p.zip_code,
       q.age AS employee_age,
       p.plan_id,
       {_build_case_expr("q.age", "p")} AS premium
FROM unnest($1::int[], $2::int[]) AS q(zip, age)
JOIN plan_pricing_col_per_age p
  ON p.zip_code = q.zip AND p.plan_year = $3
"""

EXEC_CELL_5_SINGLE = "EXECUTE cell_5_single (%s, %s, %s)"
EXEC_CELL_5_BATCH = "EXECUTE cell_5_batch (%s, %s, %s)"


# ============================================================
# Prepare / execute helpers
# ============================================================

def pg_prepare_all(conn) -> None:
    """Issue every PREPARE for cells 1, 2, 3, 5 on `conn`. Idempotent
    — `DEALLOCATE ALL` first so re-calling on the same conn is safe.
    Must be called once per connection; prepared statements are
    session-scoped."""
    statements: list[tuple[str, str]] = [
        ("cell_1_single", PREPARE_CELL_1_SINGLE),
        ("cell_1_batch",  PREPARE_CELL_1_BATCH),
        ("cell_2_single", PREPARE_CELL_2_SINGLE),
        ("cell_2_batch",  PREPARE_CELL_2_BATCH),
        ("cell_3_single", PREPARE_CELL_3_SINGLE),
        ("cell_3_batch",  PREPARE_CELL_3_BATCH),
        ("cell_5_single", PREPARE_CELL_5_SINGLE),
        ("cell_5_batch",  PREPARE_CELL_5_BATCH),
    ]

    with conn.cursor() as cur:
        cur.execute("DEALLOCATE ALL")
        for _, sql in statements:
            cur.execute(sql)


# ============================================================
# Cell single-point + batch implementations
# ============================================================

def cell_1_single(conn, zip_code: ZipCode, plan_year: Year, age: Age) -> SinglePointResult:
    with conn.cursor() as cur:
        cur.execute(EXEC_CELL_1_SINGLE, (zip_code, plan_year, age))
        return cur.fetchall()


def cell_1_batch(conn, plan_year: Year, employees: List[Employee]) -> BatchResult:
    return _pg_unnest_batch(conn, EXEC_CELL_1_BATCH, plan_year, employees)


def cell_2_single(conn, zip_code: ZipCode, plan_year: Year, age: Age) -> SinglePointResult:
    with conn.cursor() as cur:
        cur.execute(EXEC_CELL_2_SINGLE, (zip_code, plan_year, age))
        return cur.fetchall()


def cell_2_batch(conn, plan_year: Year, employees: List[Employee]) -> BatchResult:
    return _pg_unnest_batch(conn, EXEC_CELL_2_BATCH, plan_year, employees)


def cell_3_single(conn, zip_code: ZipCode, plan_year: Year, age: Age) -> SinglePointResult:
    with conn.cursor() as cur:
        cur.execute(EXEC_CELL_3_SINGLE, (zip_code, plan_year, age))
        return cur.fetchall()


def cell_3_batch(conn, plan_year: Year, employees: List[Employee]) -> BatchResult:
    return _pg_unnest_batch(conn, EXEC_CELL_3_BATCH, plan_year, employees)


def cell_5_single(conn, zip_code: ZipCode, plan_year: Year, age: Age) -> SinglePointResult:
    """One prepared statement; CASE on the bound `$3` age picks the right
    `age_N` column per row. Same shape as `cell_5_batch` for an
    apples-to-apples cell-5 story."""
    a = _validate_age(age)
    with conn.cursor() as cur:
        cur.execute(EXEC_CELL_5_SINGLE, (zip_code, plan_year, a))
        return cur.fetchall()


def cell_5_batch(conn, plan_year: Year, employees: List[Employee]) -> BatchResult:
    """Single unnest pair-join — same shape as cell 2 / cell 3 batch. The
    per-row age-column pick is a CASE on `q.age`. Replaces an earlier
    "group by age, one query per distinct age" implementation that paid
    N×roundtrip overhead and lost to cell 2 in batch mode."""
    return _pg_unnest_batch(conn, EXEC_CELL_5_BATCH, plan_year, employees)


# ============================================================
# Cassandra cells — stubbed until phase 3
# ============================================================

_CASSANDRA_PENDING = (
    "Cassandra cells (4, 6) are not yet implemented — phase 3 (DDL + load) "
    "is pending. The bench/correctness loops auto-skip these."
)


def cell_4_single(session, zip_code: ZipCode, plan_year: Year, age: Age) -> SinglePointResult:
    raise NotImplementedError(_CASSANDRA_PENDING)


def cell_4_batch(session, plan_year: Year, employees: List[Employee]) -> BatchResult:
    raise NotImplementedError(_CASSANDRA_PENDING)


def cell_6_single(session, zip_code: ZipCode, plan_year: Year, age: Age) -> SinglePointResult:
    raise NotImplementedError(_CASSANDRA_PENDING)


def cell_6_batch(session, plan_year: Year, employees: List[Employee]) -> BatchResult:
    raise NotImplementedError(_CASSANDRA_PENDING)


# ============================================================
# Shared batch helper (cells 1, 2, 3)
# ============================================================
# Why dedup before send: `unnest([z, z], [a, a])` produces two q rows that
# both join to the same DB rows, doubling the result. Bucket-by-(zip, age)
# would accumulate the same (plan, premium) twice. queries.md's "bucket by
# (zip_code, employee_age) and reassemble by input order" implies (zip, age)
# is keyed once per server-side row. Dedup before send keeps the contract
# clean and saves DB work for repeated employees.

def _pg_unnest_batch(
    conn, exec_sql: str, plan_year: Year, employees: List[Employee]
) -> BatchResult:
    distinct: list[Employee] = list(dict.fromkeys(employees))  # preserves order
    zips = [z for (z, _) in distinct]
    ages = [a for (_, a) in distinct]
    with conn.cursor() as cur:
        cur.execute(exec_sql, (zips, ages, plan_year))
        rows = cur.fetchall()
    buckets: dict[tuple[int, int], list[tuple[str, Decimal]]] = defaultdict(list)
    for (zc, ag, pid, prem) in rows:
        buckets[(int(zc), int(ag))].append((pid, prem))
    return [buckets.get((z, a), []) for (z, a) in employees]


# ============================================================
# Registry
# ============================================================

@dataclass(frozen=True)
class Cell:
    name: str
    engine: str  # "pg" | "cassandra"
    single: Callable[..., SinglePointResult]
    batch: Callable[..., BatchResult]


CELLS: dict[str, Cell] = {
    "cell_1": Cell("cell_1", "pg", cell_1_single, cell_1_batch),
    "cell_2": Cell("cell_2", "pg", cell_2_single, cell_2_batch),
    "cell_3": Cell("cell_3", "pg", cell_3_single, cell_3_batch),
    "cell_4": Cell("cell_4", "cassandra", cell_4_single, cell_4_batch),
    "cell_5": Cell("cell_5", "pg", cell_5_single, cell_5_batch),
    "cell_6": Cell("cell_6", "cassandra", cell_6_single, cell_6_batch),
}
