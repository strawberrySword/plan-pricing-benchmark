"""Phase 4 — query implementations + correctness gate.

Twelve query functions (six cells × {single-point, batch}) sharing a single
contract so phase 5's benchmark harness can iterate over them uniformly.

Single-point contract:
    fn(handle, zip_code: int, plan_year: int, age: int)
        -> list[tuple[plan_id: str, premium: Decimal]]

Batch contract:
    fn(handle, plan_year: int, employees: list[tuple[zip_code: int, age: int]])
        -> list[list[tuple[plan_id: str, premium: Decimal]]]

`handle` is whatever the cell's engine needs — a psycopg2 connection for cells
1/2/3/5, a cassandra-driver Session for cells 4/6.

Cells 4 and 6 raise NotImplementedError until phase 3 (Cassandra setup) is
done. The function objects exist so the registry shape is stable.
"""

from .cells import CELLS, Cell  # noqa: F401
