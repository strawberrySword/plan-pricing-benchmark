# Phase-5 benchmark summary

Per-cell, per-input latency. All times in ns.

Active engine: PG. Cassandra cells (4, 6) pending phase 3.

Cell 3's PK was reordered from `(zip_code, plan_year, plan_id, fips_code, age)` to `(zip_code, plan_year, age, plan_id, fips_code)` between the two runs. The original numbers are preserved in `summary_before_pk_reorder.md` / `single_point_before_pk_reorder.csv` / `batch_before_pk_reorder.csv` / `storage_before_pk_reorder.md` / `explain_before_pk_reorder/`. See **Findings** below for the comparison and why this matters.


## Findings

### Cell 2 vs cell 3 (before): the indexed read that lost to the join

In the original benchmark, cell 3 — a precomputed-per-age table reached by a primary-key index condition — was *slower* than cell 2, which does a single-table indexed read **plus a join to `age_curve` plus a multiplication**:

| | Cell 2 | Cell 3 (before) |
|---|---:|---:|
| Single-point mean | 207µs | 277µs |
| Batch mean | 5.66ms | 11.85ms |
| EXPLAIN buffers (zip 90205, age 60, 52 rows) | 58 | 90 |
| EXPLAIN cost / exec time | — / 0.159 ms | 480 / 0.157 ms |

Both queries used an index, both returned the same rows, both ran in essentially the same DB-side time on a single warm execution — but cell 3 paid ~1.5× the buffer touches on a 60×-larger heap, and cell 2's "extra" work (the `age_curve` join + multiplication) was nearly free thanks to a 336 KB reference table and Memoize cache hits 51/52.

The root cause was PK column order. Cell 3's PK had `plan_id` and `fips_code` between the predicate columns:

```
PRIMARY KEY (zip_code, plan_year, plan_id, fips_code, age)   -- before
                                  ^^^^^^^^^^^^^^^^^^
                                  not in the predicate
```

The query filters `(zip_code, plan_year, age)`. PG still pushed all three predicates into the `Index Cond`, but it had to walk all 65 age rows per plan within the `(zip_code, plan_year)` slice and filter `age` non-leading. The materialized "row per age" shape was paying for itself in storage (41 GB) but not in lookup time, because the index wasn't ordered to match the read.

### Cell 3 (after): PK reordered to match the predicate

The fix was to swap the column order so `(zip_code, plan_year, age)` is a leading prefix:

```
PRIMARY KEY (zip_code, plan_year, age, plan_id, fips_code)   -- after
```

`plan_id` and `fips_code` stay in the PK — they're still needed for per-(plan, fips) uniqueness in multi-county zips. They just move *after* `age`, which makes the cell-3 predicate a clean prefix seek.

Applied via `ALTER TABLE … DROP CONSTRAINT … ADD PRIMARY KEY …` (3:48 to rebuild the btree on 267M rows, no row rewrite). Followed by `VACUUM ANALYZE`.

### Result

Latency:

| metric | before | after | Δ |
|---|---:|---:|---:|
| Single-point mean — cell 2 | 207µs | 208µs | ~0% (control) |
| Single-point mean — cell 3 | 277µs | **180µs** | **-35%** |
| Single-point p95 — cell 3 | 465µs | 248µs | -47% |
| Single-point high-fanout mean — cell 3 | 394µs | 218µs | -45% |
| Batch mean — cell 3 | 11.85ms | **5.10ms** | **-57%** |
| EXPLAIN buffers — cell 3 (52 rows) | 90 | 56 | -38% |
| EXPLAIN cost — cell 3 | 480.36 | 212.68 | -56% |
| EXPLAIN exec time — cell 3 | 0.157 ms | 0.071 ms | -55% |

Cell 3 now sits **below** cell 2 in both single-point and batch — which is what an audience would expect from "indexed read on a precomputed table beats join + multiplication."

Storage (unexpected secondary win):

| | before | after | Δ |
|---|---:|---:|---:|
| Heap | 20.2 GB | 20.2 GB | 0 |
| Indexes | 20.7 GB | **12.4 GB** | **-40%** |
| Total | 41.0 GB | 32.6 GB | -20% |

The btree shrank 8.3 GB despite being on the same rows. Two factors at play:

1. **Leaf-level deduplication** (PG 13+, on by default): repeated key prefixes are stored once per leaf page. The new leading prefix `(zip_code, plan_year, age)` is three INTs with high repetition (many rows per `(zip, year, age)`), which dedups well. The old leading prefix `(zip_code, plan_year, plan_id)` has `plan_id` as a 14-char TEXT — much wider per entry and effectively unique per `(zip, year)` slice, so dedup couldn't compress it.
2. **Smaller per-entry payload** in the leading positions reduces tuple overhead across the whole btree.

So the same precomputed-per-age data, indexed in the order the query needs, is both ~2× faster to read **and** ~40% cheaper to store.

### Lesson for the writeup arc

Before-PK-reorder, the cell-2-vs-cell-3 result was a clean reverse case of the precompute-vs-compute thesis: materializing the age dimension into rows didn't pay because the index wasn't ordered to match the read, and the storage blowup hurt cache locality. After the reorder, the same data + correct index ordering produces the expected result — precompute beats compute, and pays back on storage too.

The arc is worth keeping both halves of in the writeup: the original numbers show *how easily a "row per age" table can fail to deliver its promise*, and the post-reorder numbers show *what an index-aware materialization actually buys*. Same materialization, two outcomes — the difference is one column-order decision.

### Open follow-up — INCLUDE base_premium for IOS

Even after the reorder, cell 3 still does heap fetches (the matched leaf entries point at heap pages to read `base_premium`). A covering UNIQUE INDEX with `INCLUDE (base_premium)` would let PG do an Index Only Scan and skip the heap entirely (assuming the visibility map is current — which it is for a static load). Not applied here; left as a possible third snapshot if we want to see how much the heap fetch was costing on top of the column-order win.




## Single-point — per cell

| cell_name | n | mean | stddev | p50 | p95 | p99 | min | max |
|---|---|---|---|---|---|---|---|---|
| cell_1 | 3000 | 4.16ms | 2.33ms | 2.72ms | 7.56ms | 8.09ms | 1.92ms | 23.22ms |
| cell_2 | 3000 | 207.6µs | 59.4µs | 186.2µs | 306.2µs | 353.8µs | 122.1µs | 623.2µs |
| cell_3 | 3000 | 179.6µs | 40.4µs | 170.6µs | 248.2µs | 296.1µs | 107.2µs | 436.0µs |
| cell_5 | 3000 | 239.0µs | 769.2µs | 181.3µs | 419.0µs | 759.3µs | 114.0µs | 38.22ms |


## Single-point — per cell × fanout bucket

| cell_name | bucket | n | mean | stddev | p50 | p95 | p99 | min | max |
|---|---|---|---|---|---|---|---|---|---|
| cell_1 | high | 1000 | 7.34ms | 795.6µs | 7.25ms | 7.92ms | 9.49ms | 6.53ms | 23.22ms |
| cell_1 | low | 1000 | 2.34ms | 498.4µs | 2.17ms | 3.76ms | 3.94ms | 1.92ms | 4.05ms |
| cell_1 | mid | 1000 | 2.81ms | 484.0µs | 2.66ms | 4.17ms | 4.40ms | 2.32ms | 4.57ms |
| cell_2 | high | 1000 | 270.7µs | 35.0µs | 269.4µs | 330.5µs | 380.1µs | 198.8µs | 549.2µs |
| cell_2 | low | 1000 | 165.5µs | 46.3µs | 149.2µs | 282.8µs | 329.7µs | 122.1µs | 461.0µs |
| cell_2 | mid | 1000 | 186.7µs | 32.2µs | 179.4µs | 236.2µs | 316.5µs | 125.5µs | 623.2µs |
| cell_3 | high | 1000 | 218.1µs | 28.3µs | 212.0µs | 270.0µs | 318.9µs | 177.9µs | 436.0µs |
| cell_3 | low | 1000 | 154.2µs | 35.6µs | 142.5µs | 240.4µs | 285.0µs | 116.0µs | 387.1µs |
| cell_3 | mid | 1000 | 166.6µs | 23.0µs | 162.2µs | 208.5µs | 240.5µs | 107.2µs | 332.3µs |
| cell_5 | high | 1000 | 338.3µs | 1.31ms | 227.8µs | 566.4µs | 1.63ms | 146.2µs | 38.22ms |
| cell_5 | low | 1000 | 159.6µs | 50.8µs | 141.7µs | 291.9µs | 335.0µs | 116.2µs | 459.3µs |
| cell_5 | mid | 1000 | 219.0µs | 199.1µs | 178.2µs | 454.2µs | 662.3µs | 114.0µs | 5.22ms |


## Batch — per cell

| cell_name | n | mean | stddev | p50 | p95 | p99 | min | max |
|---|---|---|---|---|---|---|---|---|
| cell_1 | 500 | 65.03ms | 51.59ms | 42.40ms | 179.58ms | 185.03ms | 13.81ms | 218.96ms |
| cell_2 | 500 | 5.68ms | 3.38ms | 4.77ms | 11.73ms | 12.13ms | 1.16ms | 18.99ms |
| cell_3 | 500 | 5.10ms | 3.16ms | 4.42ms | 10.68ms | 11.26ms | 826.5µs | 12.07ms |
| cell_5 | 500 | 5.90ms | 3.52ms | 5.08ms | 11.98ms | 12.42ms | 1.00ms | 12.84ms |


## Batch — per cell × census

| cell_name | label | n | mean | stddev | p50 | p95 | p99 | min | max |
|---|---|---|---|---|---|---|---|---|---|
| cell_1 | ca-low-spread | 50 | 14.17ms | 198.9µs | 14.17ms | 14.47ms | 14.55ms | 13.81ms | 14.58ms |
| cell_1 | ca-mid-young | 50 | 23.31ms | 311.7µs | 23.27ms | 23.87ms | 24.08ms | 22.54ms | 24.10ms |
| cell_1 | ca-mixed-full-age | 50 | 42.89ms | 5.79ms | 41.68ms | 44.03ms | 69.17ms | 40.78ms | 79.93ms |
| cell_1 | ca-mixed-strata | 50 | 41.80ms | 537.4µs | 41.69ms | 42.76ms | 43.47ms | 40.93ms | 43.64ms |
| cell_1 | la-metro-spread | 50 | 76.28ms | 940.6µs | 76.05ms | 77.80ms | 79.44ms | 75.01ms | 79.56ms |
| cell_1 | many-zips-age-cluster | 50 | 43.63ms | 4.73ms | 42.74ms | 44.12ms | 65.02ms | 41.54ms | 73.93ms |
| cell_1 | multi-state-ca-east | 50 | 133.00ms | 1.04ms | 132.77ms | 135.31ms | 135.78ms | 131.13ms | 136.03ms |
| cell_1 | multi-state-no-ca | 50 | 181.37ms | 6.80ms | 179.63ms | 186.34ms | 212.35ms | 177.31ms | 218.96ms |
| cell_1 | single-zip-many-ages | 50 | 76.63ms | 640.0µs | 76.63ms | 77.61ms | 78.38ms | 75.49ms | 78.55ms |
| cell_1 | tiny-5 | 50 | 17.23ms | 306.7µs | 17.25ms | 17.66ms | 17.73ms | 16.47ms | 17.74ms |
| cell_2 | ca-low-spread | 50 | 1.24ms | 49.9µs | 1.23ms | 1.35ms | 1.38ms | 1.16ms | 1.40ms |
| cell_2 | ca-mid-young | 50 | 3.25ms | 134.0µs | 3.27ms | 3.43ms | 3.62ms | 2.97ms | 3.72ms |
| cell_2 | ca-mixed-full-age | 50 | 4.47ms | 203.6µs | 4.46ms | 4.78ms | 4.93ms | 4.01ms | 5.03ms |
| cell_2 | ca-mixed-strata | 50 | 4.50ms | 274.1µs | 4.48ms | 4.92ms | 5.22ms | 3.99ms | 5.45ms |
| cell_2 | la-metro-spread | 50 | 7.38ms | 235.7µs | 7.37ms | 7.79ms | 7.94ms | 6.73ms | 7.96ms |
| cell_2 | many-zips-age-cluster | 50 | 4.95ms | 258.4µs | 4.93ms | 5.48ms | 5.55ms | 4.31ms | 5.60ms |
| cell_2 | multi-state-ca-east | 50 | 10.76ms | 1.66ms | 10.40ms | 13.61ms | 17.64ms | 9.06ms | 18.99ms |
| cell_2 | multi-state-no-ca | 50 | 11.58ms | 421.8µs | 11.65ms | 12.10ms | 12.43ms | 10.61ms | 12.57ms |
| cell_2 | single-zip-many-ages | 50 | 7.10ms | 245.5µs | 7.09ms | 7.53ms | 7.58ms | 6.61ms | 7.61ms |
| cell_2 | tiny-5 | 50 | 1.59ms | 269.2µs | 1.53ms | 2.16ms | 2.47ms | 1.19ms | 2.52ms |
| cell_3 | ca-low-spread | 50 | 918.5µs | 78.5µs | 903.4µs | 1.02ms | 1.21ms | 826.5µs | 1.33ms |
| cell_3 | ca-mid-young | 50 | 2.60ms | 111.3µs | 2.58ms | 2.75ms | 2.93ms | 2.36ms | 3.08ms |
| cell_3 | ca-mixed-full-age | 50 | 4.23ms | 289.0µs | 4.21ms | 4.67ms | 4.92ms | 3.53ms | 4.97ms |
| cell_3 | ca-mixed-strata | 50 | 4.30ms | 284.1µs | 4.26ms | 4.87ms | 4.94ms | 3.74ms | 4.98ms |
| cell_3 | la-metro-spread | 50 | 7.22ms | 299.0µs | 7.25ms | 7.71ms | 7.83ms | 6.55ms | 7.87ms |
| cell_3 | many-zips-age-cluster | 50 | 4.34ms | 330.4µs | 4.38ms | 4.83ms | 4.94ms | 3.72ms | 4.95ms |
| cell_3 | multi-state-ca-east | 50 | 9.52ms | 519.4µs | 9.59ms | 10.09ms | 10.61ms | 8.13ms | 10.72ms |
| cell_3 | multi-state-no-ca | 50 | 10.65ms | 575.0µs | 10.66ms | 11.66ms | 11.99ms | 9.03ms | 12.07ms |
| cell_3 | single-zip-many-ages | 50 | 6.23ms | 384.8µs | 6.22ms | 6.60ms | 7.49ms | 5.64ms | 8.27ms |
| cell_3 | tiny-5 | 50 | 976.5µs | 132.6µs | 926.4µs | 1.23ms | 1.39ms | 841.3µs | 1.47ms |
| cell_5 | ca-low-spread | 50 | 1.11ms | 75.5µs | 1.10ms | 1.23ms | 1.34ms | 1.00ms | 1.41ms |
| cell_5 | ca-mid-young | 50 | 3.26ms | 126.9µs | 3.24ms | 3.45ms | 3.55ms | 3.06ms | 3.58ms |
| cell_5 | ca-mixed-full-age | 50 | 4.92ms | 235.7µs | 4.93ms | 5.28ms | 5.46ms | 4.37ms | 5.59ms |
| cell_5 | ca-mixed-strata | 50 | 4.98ms | 410.6µs | 4.92ms | 5.44ms | 6.44ms | 4.37ms | 7.30ms |
| cell_5 | la-metro-spread | 50 | 8.00ms | 263.9µs | 8.00ms | 8.44ms | 8.62ms | 7.39ms | 8.70ms |
| cell_5 | many-zips-age-cluster | 50 | 5.14ms | 283.8µs | 5.10ms | 5.66ms | 5.86ms | 4.61ms | 5.90ms |
| cell_5 | multi-state-ca-east | 50 | 10.83ms | 321.4µs | 10.87ms | 11.34ms | 11.50ms | 10.15ms | 11.56ms |
| cell_5 | multi-state-no-ca | 50 | 11.99ms | 331.1µs | 11.98ms | 12.48ms | 12.74ms | 11.22ms | 12.84ms |
| cell_5 | single-zip-many-ages | 50 | 7.56ms | 152.5µs | 7.53ms | 7.80ms | 7.85ms | 7.17ms | 7.89ms |
| cell_5 | tiny-5 | 50 | 1.19ms | 106.0µs | 1.18ms | 1.28ms | 1.57ms | 1.08ms | 1.81ms |


## Batch — per-employee throughput (ns / quoted employee)

Plan.md asks for ms/quoted_employee; reported here in ns for comparability with single-point. Divide by 1e6 for ms.


| cell_name | label | n_emps | n | mean | stddev | p50 | p95 | p99 |
|---|---|---|---|---|---|---|---|---|
| cell_1 | ca-low-spread | 50 | 50 | 283.4µs | 4.0µs | 283.5µs | 289.3µs | 291.0µs |
| cell_1 | ca-mid-young | 50 | 50 | 466.3µs | 6.2µs | 465.5µs | 477.3µs | 481.6µs |
| cell_1 | ca-mixed-full-age | 50 | 50 | 857.9µs | 115.8µs | 833.6µs | 880.7µs | 1.38ms |
| cell_1 | ca-mixed-strata | 50 | 50 | 836.0µs | 10.7µs | 833.7µs | 855.3µs | 869.3µs |
| cell_1 | la-metro-spread | 50 | 50 | 1.53ms | 18.8µs | 1.52ms | 1.56ms | 1.59ms |
| cell_1 | many-zips-age-cluster | 50 | 50 | 872.5µs | 94.5µs | 854.8µs | 882.3µs | 1.30ms |
| cell_1 | multi-state-ca-east | 50 | 50 | 2.66ms | 20.8µs | 2.66ms | 2.71ms | 2.72ms |
| cell_1 | multi-state-no-ca | 50 | 50 | 3.63ms | 135.9µs | 3.59ms | 3.73ms | 4.25ms |
| cell_1 | single-zip-many-ages | 50 | 50 | 1.53ms | 12.8µs | 1.53ms | 1.55ms | 1.57ms |
| cell_1 | tiny-5 | 5 | 50 | 3.45ms | 61.3µs | 3.45ms | 3.53ms | 3.55ms |
| cell_2 | ca-low-spread | 50 | 50 | 24.8µs | 999ns | 24.7µs | 27.0µs | 27.7µs |
| cell_2 | ca-mid-young | 50 | 50 | 65.0µs | 2.7µs | 65.5µs | 68.5µs | 72.4µs |
| cell_2 | ca-mixed-full-age | 50 | 50 | 89.4µs | 4.1µs | 89.2µs | 95.7µs | 98.7µs |
| cell_2 | ca-mixed-strata | 50 | 50 | 90.0µs | 5.5µs | 89.5µs | 98.3µs | 104.4µs |
| cell_2 | la-metro-spread | 50 | 50 | 147.6µs | 4.7µs | 147.5µs | 155.7µs | 158.8µs |
| cell_2 | many-zips-age-cluster | 50 | 50 | 99.1µs | 5.2µs | 98.6µs | 109.6µs | 111.1µs |
| cell_2 | multi-state-ca-east | 50 | 50 | 215.3µs | 33.2µs | 207.9µs | 272.1µs | 352.8µs |
| cell_2 | multi-state-no-ca | 50 | 50 | 231.6µs | 8.4µs | 232.9µs | 241.9µs | 248.5µs |
| cell_2 | single-zip-many-ages | 50 | 50 | 142.0µs | 4.9µs | 141.9µs | 150.6µs | 151.7µs |
| cell_2 | tiny-5 | 5 | 50 | 318.4µs | 53.8µs | 306.8µs | 432.0µs | 493.9µs |
| cell_3 | ca-low-spread | 50 | 50 | 18.4µs | 1.6µs | 18.1µs | 20.3µs | 24.1µs |
| cell_3 | ca-mid-young | 50 | 50 | 52.0µs | 2.2µs | 51.6µs | 54.9µs | 58.5µs |
| cell_3 | ca-mixed-full-age | 50 | 50 | 84.6µs | 5.8µs | 84.1µs | 93.3µs | 98.4µs |
| cell_3 | ca-mixed-strata | 50 | 50 | 85.9µs | 5.7µs | 85.2µs | 97.4µs | 98.9µs |
| cell_3 | la-metro-spread | 50 | 50 | 144.3µs | 6.0µs | 145.0µs | 154.1µs | 156.6µs |
| cell_3 | many-zips-age-cluster | 50 | 50 | 86.9µs | 6.6µs | 87.5µs | 96.6µs | 98.7µs |
| cell_3 | multi-state-ca-east | 50 | 50 | 190.4µs | 10.4µs | 191.8µs | 201.8µs | 212.2µs |
| cell_3 | multi-state-no-ca | 50 | 50 | 213.1µs | 11.5µs | 213.1µs | 233.2µs | 239.8µs |
| cell_3 | single-zip-many-ages | 50 | 50 | 124.6µs | 7.7µs | 124.5µs | 131.9µs | 149.7µs |
| cell_3 | tiny-5 | 5 | 50 | 195.3µs | 26.5µs | 185.3µs | 246.6µs | 277.2µs |
| cell_5 | ca-low-spread | 50 | 50 | 22.2µs | 1.5µs | 22.0µs | 24.7µs | 26.8µs |
| cell_5 | ca-mid-young | 50 | 50 | 65.2µs | 2.5µs | 64.7µs | 68.9µs | 71.1µs |
| cell_5 | ca-mixed-full-age | 50 | 50 | 98.4µs | 4.7µs | 98.5µs | 105.7µs | 109.3µs |
| cell_5 | ca-mixed-strata | 50 | 50 | 99.6µs | 8.2µs | 98.5µs | 108.9µs | 128.7µs |
| cell_5 | la-metro-spread | 50 | 50 | 160.1µs | 5.3µs | 159.9µs | 168.8µs | 172.4µs |
| cell_5 | many-zips-age-cluster | 50 | 50 | 102.7µs | 5.7µs | 101.9µs | 113.2µs | 117.1µs |
| cell_5 | multi-state-ca-east | 50 | 50 | 216.6µs | 6.4µs | 217.4µs | 226.7µs | 230.1µs |
| cell_5 | multi-state-no-ca | 50 | 50 | 239.7µs | 6.6µs | 239.7µs | 249.6µs | 254.8µs |
| cell_5 | single-zip-many-ages | 50 | 50 | 151.1µs | 3.0µs | 150.6µs | 156.0µs | 157.1µs |
| cell_5 | tiny-5 | 5 | 50 | 238.5µs | 21.2µs | 236.9µs | 257.0µs | 314.2µs |
