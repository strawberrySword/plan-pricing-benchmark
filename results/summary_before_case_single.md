# Phase-5 benchmark summary

Per-cell, per-input latency. All times in ns.

Active engine: PG. Cassandra cells (4, 6) pending phase 3.

Cell 3's index was evolved across three snapshots between bench runs. The current numbers reflect **v3** (covering PK with `INCLUDE`); earlier numbers are preserved alongside.

| | PK shape | INCLUDE | snapshot files |
|---|---|---|---|
| v1 | `(zip_code, plan_year, plan_id, fips_code, age)` | none | `*_before_pk_reorder.{md,csv}`, `explain_before_pk_reorder/` |
| v2 | `(zip_code, plan_year, age, plan_id, fips_code)` | none | `*_before_include.{md,csv}`, `explain_before_include/` |
| v3 | `(zip_code, plan_year, age, plan_id, fips_code)` | `base_premium` | this file + `explain/` |

See **Findings** below for the full comparison.


## Findings

### The cell-3 index evolution: three snapshots

In the original benchmark, cell 3 — a precomputed-per-age table reached by a primary-key index condition — was *slower* than cell 2, which does a single-table indexed read **plus a join to `age_curve` plus a multiplication**. The next two snapshots tightened cell 3's index step by step.

**v1 — original PK, `age` last in the column order.** The cell-3 query filters `(zip_code, plan_year, age)`, but the PK had `plan_id` and `fips_code` between `plan_year` and `age`. PG still pushed all three predicates into the `Index Cond`, but it had to walk all 65 age rows per plan within the `(zip_code, plan_year)` slice and filter `age` non-leading. The materialized "row per age" shape was paying for itself in storage (41 GB) but not in lookup time, because the index wasn't ordered to match the read.

**v2 — PK reordered to make `(zip_code, plan_year, age)` a leading prefix.** Same key columns, just rearranged. The query becomes a clean prefix seek. `plan_id` and `fips_code` move *after* `age` — they're still needed for per-(plan, fips) uniqueness in multi-county zips. Applied via `ALTER TABLE … DROP CONSTRAINT … ADD PRIMARY KEY …` (3:48 to rebuild the btree on 267M rows, no row rewrite).

**v3 — same key order, plus `INCLUDE (base_premium)` on the index.** The PK is now a covering index: matched leaf entries already carry the value the query selects, so PG does an Index Only Scan and skips the heap entirely. Implemented via `DROP CONSTRAINT` + `CREATE UNIQUE INDEX … INCLUDE …` + `ADD CONSTRAINT … PRIMARY KEY USING INDEX …` (4:22 to rebuild). Postgres doesn't allow `INCLUDE` on a PK declared inline in `CREATE TABLE`, so the unique-index-then-promote pattern is what gives a PK constraint plus a covering payload.

### Numbers

Latency (cell 3, with cell 2 as a control):

| metric | v1 (orig) | v2 (reorder) | v3 (+ INCLUDE) | v3 vs v1 |
|---|---:|---:|---:|---:|
| Single-point mean — cell 2 | 207µs | 208µs | 206µs | ~0% (control) |
| **Single-point mean — cell 3** | **277µs** | **180µs** | **164µs** | **-41%** |
| Single-point p95 — cell 3 | 465µs | 248µs | 220µs | -53% |
| Single-point high-fanout mean — cell 3 | 394µs | 218µs | 183µs | -54% |
| **Batch mean — cell 3** | **11.85ms** | **5.10ms** | **3.66ms** | **-69%** |
| Batch mean — cell 2 | 5.66ms | 5.68ms | 5.60ms | ~0% (control) |

EXPLAIN (zip 90205, age 60, 52 rows returned):

| | v1 | v2 | v3 |
|---|---:|---:|---:|
| Plan node | Index Scan | Index Scan | **Index Only Scan** |
| Heap Fetches | (n/a) | (n/a) | **0** |
| Cost | 480.36 | 212.68 | **6.73** |
| Buffers (shared hit) | 90 | 56 | **17** |
| Execution time | 0.157 ms | 0.071 ms | **0.028 ms** |

Storage:

| | v1 | v2 | v3 |
|---|---:|---:|---:|
| Heap | 20.2 GB | 20.2 GB | 20.2 GB |
| Indexes | 20.7 GB | **12.4 GB** | 15.9 GB |
| Total | 41.0 GB | 32.6 GB | 36.2 GB |

The v1 → v2 storage win (-40% on the index) was an unexpected secondary finding: leaf-level deduplication (PG 13+, on by default) compresses repeated key prefixes per leaf page. The new leading prefix `(zip_code, plan_year, age)` is three INTs with high repetition (many rows per `(zip, year, age)`), which dedups well. The old leading prefix `(zip_code, plan_year, plan_id)` had `plan_id` as a 14-char TEXT — much wider per entry and effectively unique per `(zip, year)` slice, so dedup couldn't compress it.

v3 grows the index back to 15.9 GB because `base_premium` is now stored in every leaf entry. The trade is: +3.5 GB of index in exchange for the heap fetches disappearing — and even with that growth, v3 indexes are still ~23% smaller than v1.

### Why v2 → v3 helps batch more than single-point

Single-point: v2 → v3 saved ~16µs (180µs → 164µs, -9%). Batch: v2 → v3 saved ~1.4ms (5.10ms → 3.66ms, -28%).

The single-point query reads ~52 leaf entries and (in v2) does ~52 small heap fetches. The heap fetch cost is amortized across the whole call's overhead — Python round-trip, network, deserialization — so the relative win is modest. The batch query reads thousands of leaf entries per call (10–200 plans × 50-employee census), so the heap-fetch step is a much larger fraction of the wall-clock. Removing it compounds across every matched row.

### Lesson for the writeup arc

Three snapshots, one materialized table, three different read costs:

1. v1 shows that **materializing a dimension into rows can fail to deliver** when the index isn't ordered to match the read — the storage blowup pays for itself in lookup cost, but only if the seek is actually a seek.
2. v2 shows that **a single column-order decision can flip the result** — same data, same constraint, same number of entries fetched, just arranged so the predicate is a leading prefix. -35% single-point, -57% batch, -40% index storage.
3. v3 shows that **once the seek is right, removing the heap fetch buys the rest** — Index Only Scan converts the read into a single btree walk with no second-step heap I/O. Most of the additional win shows up in batch mode where row volume is highest.

In the writeup, this is the cleanest demonstration of the precompute-vs-compute thesis the project surfaces: materialization alone is not enough; the index has to be shaped for the query, and the payload should ride along when read patterns are stable. Cassandra's row-per-age cells (4, 6) get this *for free* because the storage layout *is* the query layout — partition + clustering keys force the issue. PG's flexibility lets you get it wrong (v1) and then iteratively right (v2, v3).




## Single-point — per cell

| cell_name | n | mean | stddev | p50 | p95 | p99 | min | max |
|---|---|---|---|---|---|---|---|---|
| cell_1 | 3000 | 4.21ms | 2.56ms | 2.75ms | 7.52ms | 7.87ms | 1.90ms | 43.06ms |
| cell_2 | 3000 | 205.9µs | 63.0µs | 188.4µs | 302.1µs | 345.8µs | 113.1µs | 838.5µs |
| cell_3 | 3000 | 163.8µs | 34.1µs | 163.8µs | 220.1µs | 258.7µs | 81.8µs | 454.4µs |
| cell_5 | 3000 | 181.6µs | 41.4µs | 175.8µs | 247.6µs | 317.6µs | 101.7µs | 488.2µs |


## Single-point — per cell × fanout bucket

| cell_name | bucket | n | mean | stddev | p50 | p95 | p99 | min | max |
|---|---|---|---|---|---|---|---|---|---|
| cell_1 | high | 1000 | 7.38ms | 1.79ms | 7.22ms | 7.72ms | 12.23ms | 6.60ms | 43.06ms |
| cell_1 | low | 1000 | 2.40ms | 1.02ms | 2.17ms | 3.83ms | 4.12ms | 1.90ms | 17.05ms |
| cell_1 | mid | 1000 | 2.83ms | 465.4µs | 2.70ms | 4.15ms | 4.34ms | 2.33ms | 4.53ms |
| cell_2 | high | 1000 | 273.9µs | 28.7µs | 270.6µs | 322.7µs | 364.2µs | 230.0µs | 562.7µs |
| cell_2 | low | 1000 | 153.3µs | 48.6µs | 137.2µs | 258.7µs | 300.3µs | 113.1µs | 838.5µs |
| cell_2 | mid | 1000 | 190.6µs | 33.3µs | 181.9µs | 246.6µs | 321.5µs | 127.9µs | 454.9µs |
| cell_3 | high | 1000 | 183.4µs | 22.6µs | 177.9µs | 223.2µs | 266.0µs | 141.7µs | 374.3µs |
| cell_3 | low | 1000 | 139.3µs | 36.4µs | 131.9µs | 219.9µs | 256.5µs | 81.8µs | 317.4µs |
| cell_3 | mid | 1000 | 168.6µs | 25.6µs | 162.7µs | 208.6µs | 250.7µs | 135.0µs | 454.4µs |
| cell_5 | high | 1000 | 212.2µs | 31.3µs | 207.2µs | 262.5µs | 344.0µs | 146.0µs | 422.0µs |
| cell_5 | low | 1000 | 156.2µs | 34.9µs | 144.5µs | 239.7µs | 268.1µs | 101.7µs | 378.4µs |
| cell_5 | mid | 1000 | 176.5µs | 36.7µs | 168.6µs | 225.6µs | 352.6µs | 130.4µs | 488.2µs |


## Batch — per cell

| cell_name | n | mean | stddev | p50 | p95 | p99 | min | max |
|---|---|---|---|---|---|---|---|---|
| cell_1 | 500 | 65.09ms | 51.23ms | 42.59ms | 179.04ms | 180.83ms | 13.67ms | 183.30ms |
| cell_2 | 500 | 5.60ms | 3.30ms | 4.62ms | 11.57ms | 12.18ms | 1.18ms | 12.88ms |
| cell_3 | 500 | 3.66ms | 2.11ms | 3.02ms | 7.28ms | 7.54ms | 680.2µs | 7.90ms |
| cell_5 | 500 | 6.15ms | 3.70ms | 5.42ms | 12.55ms | 13.63ms | 1.01ms | 15.21ms |


## Batch — per cell × census

| cell_name | label | n | mean | stddev | p50 | p95 | p99 | min | max |
|---|---|---|---|---|---|---|---|---|---|
| cell_1 | ca-low-spread | 50 | 14.25ms | 280.1µs | 14.23ms | 14.66ms | 15.10ms | 13.67ms | 15.45ms |
| cell_1 | ca-mid-young | 50 | 23.54ms | 339.2µs | 23.49ms | 23.91ms | 24.73ms | 23.11ms | 25.41ms |
| cell_1 | ca-mixed-full-age | 50 | 42.13ms | 915.3µs | 41.85ms | 43.76ms | 45.32ms | 41.17ms | 46.33ms |
| cell_1 | ca-mixed-strata | 50 | 43.80ms | 3.55ms | 42.64ms | 49.09ms | 58.60ms | 41.73ms | 63.74ms |
| cell_1 | la-metro-spread | 50 | 76.47ms | 847.2µs | 76.37ms | 78.11ms | 78.66ms | 75.03ms | 78.82ms |
| cell_1 | many-zips-age-cluster | 50 | 42.34ms | 315.2µs | 42.36ms | 42.86ms | 43.02ms | 41.55ms | 43.04ms |
| cell_1 | multi-state-ca-east | 50 | 133.86ms | 7.05ms | 132.41ms | 134.51ms | 167.74ms | 131.10ms | 174.08ms |
| cell_1 | multi-state-no-ca | 50 | 179.31ms | 1.13ms | 179.06ms | 181.44ms | 182.74ms | 177.60ms | 183.30ms |
| cell_1 | single-zip-many-ages | 50 | 77.86ms | 4.82ms | 76.53ms | 81.53ms | 100.46ms | 75.30ms | 104.12ms |
| cell_1 | tiny-5 | 50 | 17.39ms | 191.4µs | 17.42ms | 17.66ms | 17.80ms | 16.96ms | 17.86ms |
| cell_2 | ca-low-spread | 50 | 1.28ms | 88.2µs | 1.27ms | 1.42ms | 1.63ms | 1.18ms | 1.73ms |
| cell_2 | ca-mid-young | 50 | 3.32ms | 115.2µs | 3.32ms | 3.51ms | 3.55ms | 3.03ms | 3.56ms |
| cell_2 | ca-mixed-full-age | 50 | 4.41ms | 214.7µs | 4.38ms | 4.75ms | 4.82ms | 3.95ms | 4.85ms |
| cell_2 | ca-mixed-strata | 50 | 4.44ms | 209.4µs | 4.45ms | 4.74ms | 4.92ms | 4.00ms | 4.99ms |
| cell_2 | la-metro-spread | 50 | 7.39ms | 302.2µs | 7.36ms | 7.88ms | 8.12ms | 6.58ms | 8.28ms |
| cell_2 | many-zips-age-cluster | 50 | 4.68ms | 256.2µs | 4.70ms | 5.03ms | 5.12ms | 4.15ms | 5.17ms |
| cell_2 | multi-state-ca-east | 50 | 10.18ms | 523.9µs | 10.17ms | 10.87ms | 11.07ms | 8.87ms | 11.07ms |
| cell_2 | multi-state-no-ca | 50 | 11.68ms | 417.0µs | 11.57ms | 12.48ms | 12.73ms | 10.75ms | 12.88ms |
| cell_2 | single-zip-many-ages | 50 | 7.15ms | 219.8µs | 7.12ms | 7.57ms | 7.63ms | 6.77ms | 7.65ms |
| cell_2 | tiny-5 | 50 | 1.43ms | 196.1µs | 1.37ms | 1.86ms | 2.09ms | 1.23ms | 2.19ms |
| cell_3 | ca-low-spread | 50 | 828.9µs | 41.8µs | 822.9µs | 898.6µs | 929.6µs | 759.6µs | 952.5µs |
| cell_3 | ca-mid-young | 50 | 2.20ms | 72.7µs | 2.19ms | 2.34ms | 2.39ms | 2.06ms | 2.42ms |
| cell_3 | ca-mixed-full-age | 50 | 2.92ms | 127.7µs | 2.92ms | 3.15ms | 3.27ms | 2.71ms | 3.33ms |
| cell_3 | ca-mixed-strata | 50 | 2.94ms | 112.7µs | 2.94ms | 3.11ms | 3.20ms | 2.65ms | 3.27ms |
| cell_3 | la-metro-spread | 50 | 5.07ms | 148.6µs | 5.07ms | 5.25ms | 5.47ms | 4.80ms | 5.64ms |
| cell_3 | many-zips-age-cluster | 50 | 3.10ms | 185.5µs | 3.06ms | 3.47ms | 3.64ms | 2.71ms | 3.68ms |
| cell_3 | multi-state-ca-east | 50 | 6.24ms | 208.7µs | 6.23ms | 6.61ms | 6.81ms | 5.81ms | 6.86ms |
| cell_3 | multi-state-no-ca | 50 | 7.31ms | 194.3µs | 7.28ms | 7.59ms | 7.85ms | 6.93ms | 7.90ms |
| cell_3 | single-zip-many-ages | 50 | 5.22ms | 361.2µs | 5.21ms | 5.70ms | 6.45ms | 4.76ms | 7.16ms |
| cell_3 | tiny-5 | 50 | 749.0µs | 46.6µs | 742.0µs | 827.5µs | 899.6µs | 680.2µs | 922.8µs |
| cell_5 | ca-low-spread | 50 | 1.14ms | 66.8µs | 1.13ms | 1.24ms | 1.30ms | 1.01ms | 1.31ms |
| cell_5 | ca-mid-young | 50 | 3.30ms | 147.7µs | 3.28ms | 3.55ms | 3.76ms | 3.02ms | 3.86ms |
| cell_5 | ca-mixed-full-age | 50 | 5.29ms | 184.8µs | 5.29ms | 5.59ms | 5.77ms | 4.78ms | 5.80ms |
| cell_5 | ca-mixed-strata | 50 | 5.43ms | 430.5µs | 5.44ms | 5.86ms | 6.72ms | 4.38ms | 7.42ms |
| cell_5 | la-metro-spread | 50 | 7.91ms | 223.7µs | 7.86ms | 8.29ms | 8.43ms | 7.46ms | 8.47ms |
| cell_5 | many-zips-age-cluster | 50 | 5.25ms | 292.2µs | 5.20ms | 5.77ms | 5.94ms | 4.75ms | 5.95ms |
| cell_5 | multi-state-ca-east | 50 | 11.30ms | 385.8µs | 11.29ms | 11.94ms | 12.07ms | 10.44ms | 12.13ms |
| cell_5 | multi-state-no-ca | 50 | 12.77ms | 686.2µs | 12.59ms | 14.07ms | 14.81ms | 11.73ms | 15.21ms |
| cell_5 | single-zip-many-ages | 50 | 7.85ms | 413.5µs | 7.73ms | 8.77ms | 8.97ms | 7.33ms | 9.07ms |
| cell_5 | tiny-5 | 50 | 1.25ms | 148.7µs | 1.20ms | 1.45ms | 1.79ms | 1.08ms | 2.00ms |


## Batch — per-employee throughput (ns / quoted employee)

Plan.md asks for ms/quoted_employee; reported here in ns for comparability with single-point. Divide by 1e6 for ms.


| cell_name | label | n_emps | n | mean | stddev | p50 | p95 | p99 |
|---|---|---|---|---|---|---|---|---|
| cell_1 | ca-low-spread | 50 | 50 | 285.0µs | 5.6µs | 284.5µs | 293.1µs | 302.1µs |
| cell_1 | ca-mid-young | 50 | 50 | 470.7µs | 6.8µs | 469.8µs | 478.2µs | 494.7µs |
| cell_1 | ca-mixed-full-age | 50 | 50 | 842.5µs | 18.3µs | 836.9µs | 875.3µs | 906.4µs |
| cell_1 | ca-mixed-strata | 50 | 50 | 876.1µs | 71.1µs | 852.9µs | 981.8µs | 1.17ms |
| cell_1 | la-metro-spread | 50 | 50 | 1.53ms | 16.9µs | 1.53ms | 1.56ms | 1.57ms |
| cell_1 | many-zips-age-cluster | 50 | 50 | 846.9µs | 6.3µs | 847.2µs | 857.3µs | 860.4µs |
| cell_1 | multi-state-ca-east | 50 | 50 | 2.68ms | 141.0µs | 2.65ms | 2.69ms | 3.35ms |
| cell_1 | multi-state-no-ca | 50 | 50 | 3.59ms | 22.6µs | 3.58ms | 3.63ms | 3.65ms |
| cell_1 | single-zip-many-ages | 50 | 50 | 1.56ms | 96.5µs | 1.53ms | 1.63ms | 2.01ms |
| cell_1 | tiny-5 | 5 | 50 | 3.48ms | 38.3µs | 3.48ms | 3.53ms | 3.56ms |
| cell_2 | ca-low-spread | 50 | 50 | 25.7µs | 1.8µs | 25.3µs | 28.4µs | 32.6µs |
| cell_2 | ca-mid-young | 50 | 50 | 66.4µs | 2.3µs | 66.4µs | 70.2µs | 71.0µs |
| cell_2 | ca-mixed-full-age | 50 | 50 | 88.2µs | 4.3µs | 87.6µs | 94.9µs | 96.4µs |
| cell_2 | ca-mixed-strata | 50 | 50 | 88.8µs | 4.2µs | 89.0µs | 94.8µs | 98.5µs |
| cell_2 | la-metro-spread | 50 | 50 | 147.7µs | 6.0µs | 147.2µs | 157.7µs | 162.4µs |
| cell_2 | many-zips-age-cluster | 50 | 50 | 93.7µs | 5.1µs | 94.1µs | 100.7µs | 102.4µs |
| cell_2 | multi-state-ca-east | 50 | 50 | 203.6µs | 10.5µs | 203.5µs | 217.4µs | 221.5µs |
| cell_2 | multi-state-no-ca | 50 | 50 | 233.6µs | 8.3µs | 231.4µs | 249.7µs | 254.5µs |
| cell_2 | single-zip-many-ages | 50 | 50 | 143.0µs | 4.4µs | 142.4µs | 151.4µs | 152.7µs |
| cell_2 | tiny-5 | 5 | 50 | 286.6µs | 39.2µs | 273.7µs | 372.0µs | 418.8µs |
| cell_3 | ca-low-spread | 50 | 50 | 16.6µs | 835ns | 16.5µs | 18.0µs | 18.6µs |
| cell_3 | ca-mid-young | 50 | 50 | 44.0µs | 1.5µs | 43.8µs | 46.7µs | 47.8µs |
| cell_3 | ca-mixed-full-age | 50 | 50 | 58.4µs | 2.6µs | 58.4µs | 62.9µs | 65.3µs |
| cell_3 | ca-mixed-strata | 50 | 50 | 58.8µs | 2.3µs | 58.8µs | 62.2µs | 63.9µs |
| cell_3 | la-metro-spread | 50 | 50 | 101.4µs | 3.0µs | 101.3µs | 105.1µs | 109.3µs |
| cell_3 | many-zips-age-cluster | 50 | 50 | 61.9µs | 3.7µs | 61.3µs | 69.4µs | 72.7µs |
| cell_3 | multi-state-ca-east | 50 | 50 | 124.9µs | 4.2µs | 124.7µs | 132.2µs | 136.1µs |
| cell_3 | multi-state-no-ca | 50 | 50 | 146.1µs | 3.9µs | 145.7µs | 151.7µs | 157.1µs |
| cell_3 | single-zip-many-ages | 50 | 50 | 104.5µs | 7.2µs | 104.1µs | 114.0µs | 129.1µs |
| cell_3 | tiny-5 | 5 | 50 | 149.8µs | 9.3µs | 148.4µs | 165.5µs | 179.9µs |
| cell_5 | ca-low-spread | 50 | 50 | 22.7µs | 1.3µs | 22.6µs | 24.7µs | 26.0µs |
| cell_5 | ca-mid-young | 50 | 50 | 66.1µs | 3.0µs | 65.6µs | 70.9µs | 75.3µs |
| cell_5 | ca-mixed-full-age | 50 | 50 | 105.9µs | 3.7µs | 105.8µs | 111.9µs | 115.5µs |
| cell_5 | ca-mixed-strata | 50 | 50 | 108.6µs | 8.6µs | 108.8µs | 117.1µs | 134.5µs |
| cell_5 | la-metro-spread | 50 | 50 | 158.2µs | 4.5µs | 157.2µs | 165.9µs | 168.5µs |
| cell_5 | many-zips-age-cluster | 50 | 50 | 105.0µs | 5.8µs | 103.9µs | 115.3µs | 118.8µs |
| cell_5 | multi-state-ca-east | 50 | 50 | 226.0µs | 7.7µs | 225.8µs | 238.8µs | 241.5µs |
| cell_5 | multi-state-no-ca | 50 | 50 | 255.4µs | 13.7µs | 251.7µs | 281.3µs | 296.2µs |
| cell_5 | single-zip-many-ages | 50 | 50 | 157.1µs | 8.3µs | 154.5µs | 175.5µs | 179.4µs |
| cell_5 | tiny-5 | 5 | 50 | 249.3µs | 29.7µs | 239.7µs | 290.6µs | 357.6µs |
