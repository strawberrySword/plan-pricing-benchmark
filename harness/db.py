"""Postgres connection helper.

Single-connection context manager. The benchmark harness will hold one open
connection per cell across all iterations (pool pre-warmed = "near-zero
acquire" per queries.md timing-boundary spec); the correctness gate uses
the same shape one cell at a time.
"""

from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

import psycopg2

from .config import PG_DSN


@contextmanager
def pg_connect(dsn: str = PG_DSN) -> Iterator["psycopg2.extensions.connection"]:
    conn = psycopg2.connect(dsn)
    try:
        yield conn
    finally:
        conn.close()
