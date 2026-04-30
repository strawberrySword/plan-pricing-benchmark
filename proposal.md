# Final Project Proposal — Plan-Pricing: Precompute-vs-Compute, and How You Lay It Out

**Student:** Shahar Glam
**Course:** Big Data (2026)
**Date:** 2026-04-22

## One-line summary

Take a real hot read from Zorro's quote-generation flow and implement it six ways across two axes — *what's precomputed* and *how the precomputed data is laid out* — on both Postgres and Cassandra, then benchmark.

## Context

Zorro's quote flow reads from `sf_plan_pricing_zip` (Postgres): one row per `(plan, zip, fips, year)` with a single `base_premium`. That table is produced by an upstream PySpark pipeline (`data-warehouse/src/tornado/silver/normalize_plan_pricing.py`) via a 4-way INNER JOIN over four normalized source tables:

- `cdc_plans` — one row per plan
- `cdc_pricings` — one row per `(plan, rating_area)` with **per-age premiums** in 65 columns (`age_0` … `age_64`), plus tobacco variants
- `cdc_zip_counties` — rating-area ↔ zip/county mapping
- `cdc_service_area_zip_counties` — which zips each plan's service area actually serves

Two observations drive this project:

1. **The pipeline precomputes the join** (`sf_plan_pricing_zip`) — but keeps only one of the per-age columns (`age_21` for most states, `single` for VT/NY). The other 64 age premiums are discarded.
2. **At quote time**, the system multiplies that single `base_premium` by a **state-specific** age-curve (keyed by `(state, age)`) to reconstruct the per-age premium it just threw away.

So production already does one form of precomputation (the join) but *not* another (per-age premiums) — and when it does eventually materialize per-age data in a hypothetical refactor, there are *two* shapes to choose from (row-per-age vs column-per-age), each with different physical behavior. The course's central thesis — pay at write time, query-first wide-row modeling, layout matters — applies directly to every one of these choices.

## Question

For the hot read *"given `(zip, year, age)`, return base_premium for every available plan"*:

1. What does the fully normalized version (4-way join + age curve) cost?
2. How much does the production form (precomputed join) save?
3. How much does materializing per-age premiums save on top?
4. Does **layout** (row-per-age vs column-per-age) matter, and does the answer flip between PG and Cassandra?

## The six implementations

Same logical query throughout. Two axes of choice.

| # | Store | Materialized | Age layout | Query shape |
|---|---|---|---|---|
| 1 | Postgres | — (4 CDC tables + state-keyed `age_curve`) | `age_21 × factor` computed in SQL | 5-way JOIN including `age_curve` |
| 2 | Postgres | `sf_plan_pricing_zip` + `age_curve` | `base_premium × factor` computed in SQL | single-table scan + `age_curve` join |
| 3 | Postgres | join + age | **row-per-age**: PK `(zip, year, plan_id, age)` | PK point-range, direct read |
| 4 | Cassandra | join + age | **row-per-age**: partition `((zip, year))`, clustering `(plan_id, age)` | single-partition range with age equality |
| 5 | Postgres | join + age | **column-per-age**: 65 columns (`age_0`..`age_64`) per (plan, zip) row | pick the one column from the row |
| 6 | Cassandra | join + age | **column-per-age**: partition `((zip, year))`, clustering `(plan_id)`, 65 named cells | single cell read within partition |

**Pair structure:**
- Cells 3–4 are **schema-twins on the row-per-age layout** (same columns, same key ordering, different engine).
- Cells 5–6 are **schema-twins on the column-per-age layout**.

This lets every interesting comparison be a one-variable change:

| Comparison | Varies | Holds constant |
|---|---|---|
| 1 → 2 | what's materialized | engine, age layout (curve-based) |
| 2 → 3 | age materialized? | engine |
| 3 vs 5 | age layout (row vs col) | engine (PG) |
| 4 vs 6 | age layout (row vs col) | engine (Cassandra) |
| 3 vs 4 | engine | age layout (row-per-age) |
| 5 vs 6 | engine | age layout (column-per-age) |

Column-per-age is especially interesting because it's the shape the **source** `cdc_pricings` already stores, and it's the closest relational projection of the original Bigtable "sparse sorted map" that `06-bigtable/bigtable.md` describes. Row-per-age is what `exercises/problem-set-3.md` templates as the idiomatic Cassandra wide row. This project tests both against each other on both engines.

## What I'll measure

Two access patterns, both in scope:

- **Single-point:** one employee's pricing lookup — cleanest per-call comparison between cells.
- **Batch (~50-employee census):** the realistic production access pattern. Particularly important for Cassandra cells 4 and 6, which can't do an efficient cross-partition `IN` and instead fan out to N parallel async reads — exactly the distributed-reads story from `04-distributed-databases/cap-theorem.md`.

Captured per cell, per mode:

- Latency: p50 / p95 / p99 warm-cache
- Per-employee throughput (batch mode)
- `EXPLAIN (ANALYZE, BUFFERS)` for every Postgres cell
- Cassandra `TRACING` for cells 4 and 6; partition sizes vs the 100MB guidance from `07-cassandra/cassandra-foundations.md:272`
- Storage footprint per cell
- Projected behavior at 10× / 100× scale (discussed, not measured)

## Correctness check (phase-1 open question)

Before benchmarking, verify whether source `cdc_pricings.age_N` equals `source.age_21 × age_curve[N]`. If they disagree — and they may, if the age curve was introduced after the raw per-age data — cells 1–2 and cells 3–6 compute *semantically different* results. That's a genuine finding about the production data, worth the writeup either way.

## Partition sizing sanity (Cassandra, cells 4 and 6)

Per `(zip, year)` partition, either layout: ~200 plans × 65 ages × ~50 bytes ≈ 650 KB. Well under the 100MB target. No bucketing needed, either layout.

## Deliverables

- Repo with loaders, six schemas, six query implementations, the benchmark runner, and the raw results.
- Writeup (~5–7 pages): schemas, methodology, results, and discussion tying each comparison back to course material.

## Scope — what I'm **not** doing

- Not refactoring the production `create_quote_employees_v2()` PL/pgSQL function.
- Not touching any prod database.
- Read path only.
- Data subset: one or two states, laptop-scale.
- Not modeling tobacco status — pick non-tobacco and say so.

## Estimated effort

~17–23 hours across 3 weekends.

## Course connection

| Course topic | How it shows up |
|---|---|
| `03-data-modeling/relational-modeling.md` | ER + normalization of the CDC source schema (cell 1) |
| `04-distributed-databases/cap-theorem.md` | Motivates why Cassandra can't do cell 1's join |
| `06-bigtable/bigtable.md` | The sparse-sorted-map / wide-column origin — directly relevant to cell 6 |
| `07-cassandra/cassandra-foundations.md` | Partition/clustering design, layout choice, partition sizing |
| `07-cassandra/cql.md` | DDL for cells 4 and 6 |
| `07-cassandra/java-driver.md` | Benchmark client |
| `07-cassandra/astradb.md` | Hosted target |
| `exercises/problem-set-3.md` | Template for cell-4 row-per-age wide row |
