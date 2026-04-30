# Phase-5 benchmark summary

Per-cell, per-input latency. All times in ns.

Active engine: PG. Cassandra cells (4, 6) pending phase 3.


## Findings

### Cell 3 is slower than cell 2, even though cell 3 is "just an indexed read"

This is the most counterintuitive single-point result. Cell 2 does a single-table indexed read **plus a join to `age_curve` plus a multiplication**, and still beats cell 3, which is the precomputed-per-age table reached by a primary-key index condition. Mean single-point: cell 2 = 207µs, cell 3 = 277µs.

The EXPLAINs (`results/explain/cell_{2,3}_single_input14_zip90205_age60.txt`, returning 52 rows) show DB-side execution is nearly identical — 0.159 ms vs 0.157 ms — so the gap lives in buffer-walking and heap-fetch volume, not in plan shape:

| | Cell 2 | Cell 3 |
|---|---:|---:|
| Buffers (shared hit) | 58 | 90 |
| Heap size | 300 MB | 20 GB |
| Index size | 391 MB | 21 GB |
| Rows in table | 4.1M | 266.7M |
| Join cost | `age_curve` 336 KB, Memoize hits 51/52 | none |

Why cell 3 pays a steady tax despite using the PK:

1. **PK column order is `(zip_code, plan_year, plan_id, age)`** — `plan_id` sits between the predicate columns. PG still pushes all three equalities into the `Index Cond`, but it walks more leaf entries within the `(zip, plan_year)` slice (65 age rows per plan) than cell 2 walks within its `(zip_code)` index (one row per plan). Result: ~1.5× more buffer hits per query (90 vs 58 in the worked example).
2. **Heap is 60× larger** (20 GB vs 300 MB). For matched-row heap fetches, locality is worse and cache pressure across many distinct queries is higher.
3. **Cell 2's "extra work" is essentially free.** `age_curve` is 336 KB and gets PK-looked-up via Memoize with 51/52 cache hits — the entire join + multiplication adds 3 buffer hits.

Lesson for the writeup arc: **materializing a dimension into rows only beats compute when the index is ordered to match the read AND the storage blowup doesn't blow out the cache.** Here the row-per-age layout 65×'s the storage and the chosen PK column order doesn't quite fit the query, so the precomputation costs more than the join-and-multiply it was supposed to replace. This is a clean reverse case of the precompute-vs-compute thesis.

### Tightening cell 3 (not done — kept as written-up follow-up)

Two changes would make cell 3 "what your audience probably expects":

- **Reorder the PK** to `(zip_code, plan_year, age, plan_id)`. The query becomes a leading-prefix seek instead of a sliced-then-filtered scan.
- **Cover the payload** with `CREATE UNIQUE INDEX ... (zip_code, plan_year, age, plan_id) INCLUDE (base_premium)`. PG does an Index Only Scan and never touches the heap (after `VACUUM` updates the visibility map — a one-time concern for a static benchmark table).

Not applied to the benchmarked cell 3 because the as-built shape is the one that demonstrates the lesson above. If we re-run with the tightened index as a second variant, expectation is that cell 3 slots below cell 2 — which would *also* be a clean result, just a different one.


## Single-point — per cell

| cell_name | n | mean | stddev | p50 | p95 | p99 | min | max |
|---|---|---|---|---|---|---|---|---|
| cell_1 | 3000 | 4.18ms | 2.47ms | 2.72ms | 7.47ms | 7.84ms | 1.94ms | 37.69ms |
| cell_2 | 3000 | 206.8µs | 59.6µs | 185.8µs | 305.9µs | 353.1µs | 103.5µs | 627.8µs |
| cell_3 | 3000 | 276.9µs | 107.9µs | 243.2µs | 465.4µs | 530.4µs | 132.8µs | 672.9µs |
| cell_5 | 3000 | 182.4µs | 42.6µs | 172.4µs | 254.7µs | 288.8µs | 112.2µs | 411.5µs |


## Single-point — per cell × fanout bucket

| cell_name | bucket | n | mean | stddev | p50 | p95 | p99 | min | max |
|---|---|---|---|---|---|---|---|---|---|
| cell_1 | high | 1000 | 7.32ms | 1.45ms | 7.17ms | 7.67ms | 11.75ms | 6.62ms | 37.69ms |
| cell_1 | low | 1000 | 2.41ms | 1.04ms | 2.17ms | 3.90ms | 4.04ms | 1.94ms | 15.38ms |
| cell_1 | mid | 1000 | 2.81ms | 493.4µs | 2.66ms | 4.18ms | 4.47ms | 2.29ms | 4.98ms |
| cell_2 | high | 1000 | 273.0µs | 36.0µs | 268.7µs | 332.1µs | 390.5µs | 200.0µs | 627.8µs |
| cell_2 | low | 1000 | 163.8µs | 46.6µs | 146.5µs | 276.8µs | 322.4µs | 103.5µs | 446.7µs |
| cell_2 | mid | 1000 | 183.6µs | 20.6µs | 178.8µs | 219.6µs | 256.7µs | 145.1µs | 356.0µs |
| cell_3 | high | 1000 | 393.6µs | 48.8µs | 389.9µs | 478.6µs | 547.9µs | 307.9µs | 672.9µs |
| cell_3 | low | 1000 | 192.4µs | 100.0µs | 158.3µs | 482.8µs | 525.5µs | 132.8µs | 646.5µs |
| cell_3 | mid | 1000 | 244.8µs | 27.5µs | 237.7µs | 303.2µs | 335.7µs | 199.3µs | 417.7µs |
| cell_5 | high | 1000 | 225.9µs | 28.7µs | 220.4µs | 272.9µs | 339.0µs | 183.5µs | 411.5µs |
| cell_5 | low | 1000 | 149.9µs | 34.7µs | 136.7µs | 235.1µs | 268.8µs | 112.2µs | 361.8µs |
| cell_5 | mid | 1000 | 171.4µs | 18.8µs | 167.1µs | 209.6µs | 231.2µs | 142.0µs | 271.5µs |


## Batch — per cell

| cell_name | n | mean | stddev | p50 | p95 | p99 | min | max |
|---|---|---|---|---|---|---|---|---|
| cell_1 | 500 | 65.37ms | 52.09ms | 42.40ms | 180.80ms | 182.42ms | 13.97ms | 265.63ms |
| cell_2 | 500 | 5.66ms | 3.31ms | 4.80ms | 11.68ms | 12.05ms | 1.16ms | 12.19ms |
| cell_3 | 500 | 11.85ms | 7.34ms | 10.10ms | 24.44ms | 24.93ms | 1.75ms | 25.34ms |
| cell_5 | 500 | 6.49ms | 3.96ms | 5.47ms | 13.35ms | 13.85ms | 1.06ms | 14.43ms |


## Batch — per cell × census

| cell_name | label | n | mean | stddev | p50 | p95 | p99 | min | max |
|---|---|---|---|---|---|---|---|---|---|
| cell_1 | ca-low-spread | 50 | 14.27ms | 129.2µs | 14.28ms | 14.51ms | 14.54ms | 13.97ms | 14.55ms |
| cell_1 | ca-mid-young | 50 | 23.55ms | 1.86ms | 23.26ms | 23.82ms | 30.37ms | 22.80ms | 36.48ms |
| cell_1 | ca-mixed-full-age | 50 | 41.97ms | 424.0µs | 41.91ms | 42.49ms | 43.52ms | 41.38ms | 43.95ms |
| cell_1 | ca-mixed-strata | 50 | 41.93ms | 319.5µs | 41.92ms | 42.41ms | 42.77ms | 41.09ms | 42.78ms |
| cell_1 | la-metro-spread | 50 | 76.75ms | 855.0µs | 76.66ms | 78.36ms | 78.82ms | 75.38ms | 78.88ms |
| cell_1 | many-zips-age-cluster | 50 | 42.84ms | 396.8µs | 42.82ms | 43.51ms | 43.72ms | 42.15ms | 43.79ms |
| cell_1 | multi-state-ca-east | 50 | 133.41ms | 867.6µs | 133.19ms | 135.03ms | 135.71ms | 131.39ms | 136.15ms |
| cell_1 | multi-state-no-ca | 50 | 182.65ms | 11.90ms | 180.82ms | 183.06ms | 225.33ms | 179.11ms | 265.63ms |
| cell_1 | single-zip-many-ages | 50 | 78.59ms | 7.75ms | 77.20ms | 78.94ms | 110.69ms | 75.97ms | 131.43ms |
| cell_1 | tiny-5 | 50 | 17.73ms | 282.2µs | 17.78ms | 18.05ms | 18.12ms | 17.03ms | 18.15ms |
| cell_2 | ca-low-spread | 50 | 1.29ms | 91.6µs | 1.29ms | 1.42ms | 1.58ms | 1.17ms | 1.70ms |
| cell_2 | ca-mid-young | 50 | 3.31ms | 167.1µs | 3.31ms | 3.67ms | 3.80ms | 3.05ms | 3.83ms |
| cell_2 | ca-mixed-full-age | 50 | 4.67ms | 266.8µs | 4.63ms | 5.14ms | 5.20ms | 3.97ms | 5.23ms |
| cell_2 | ca-mixed-strata | 50 | 4.76ms | 232.2µs | 4.74ms | 5.13ms | 5.41ms | 4.40ms | 5.50ms |
| cell_2 | la-metro-spread | 50 | 7.59ms | 754.5µs | 7.44ms | 9.02ms | 10.74ms | 6.94ms | 10.99ms |
| cell_2 | many-zips-age-cluster | 50 | 4.63ms | 225.2µs | 4.60ms | 5.03ms | 5.04ms | 4.22ms | 5.05ms |
| cell_2 | multi-state-ca-east | 50 | 10.27ms | 609.0µs | 10.33ms | 11.11ms | 11.64ms | 8.75ms | 11.88ms |
| cell_2 | multi-state-no-ca | 50 | 11.60ms | 342.8µs | 11.68ms | 12.13ms | 12.18ms | 10.85ms | 12.19ms |
| cell_2 | single-zip-many-ages | 50 | 7.06ms | 264.6µs | 7.02ms | 7.37ms | 8.04ms | 6.65ms | 8.11ms |
| cell_2 | tiny-5 | 50 | 1.37ms | 164.4µs | 1.30ms | 1.66ms | 1.92ms | 1.16ms | 2.12ms |
| cell_3 | ca-low-spread | 50 | 1.91ms | 83.4µs | 1.91ms | 2.03ms | 2.16ms | 1.75ms | 2.24ms |
| cell_3 | ca-mid-young | 50 | 6.17ms | 172.1µs | 6.17ms | 6.40ms | 6.66ms | 5.82ms | 6.81ms |
| cell_3 | ca-mixed-full-age | 50 | 9.49ms | 375.7µs | 9.47ms | 9.99ms | 10.22ms | 8.43ms | 10.30ms |
| cell_3 | ca-mixed-strata | 50 | 9.50ms | 399.8µs | 9.53ms | 10.16ms | 10.20ms | 8.63ms | 10.21ms |
| cell_3 | la-metro-spread | 50 | 16.34ms | 442.1µs | 16.45ms | 17.00ms | 17.25ms | 15.26ms | 17.29ms |
| cell_3 | many-zips-age-cluster | 50 | 10.55ms | 409.8µs | 10.55ms | 11.15ms | 11.30ms | 9.64ms | 11.34ms |
| cell_3 | multi-state-ca-east | 50 | 22.40ms | 787.6µs | 22.44ms | 23.59ms | 23.90ms | 20.30ms | 24.10ms |
| cell_3 | multi-state-no-ca | 50 | 24.43ms | 434.8µs | 24.44ms | 25.05ms | 25.22ms | 23.07ms | 25.34ms |
| cell_3 | single-zip-many-ages | 50 | 15.35ms | 688.6µs | 15.32ms | 16.13ms | 16.85ms | 14.18ms | 17.45ms |
| cell_3 | tiny-5 | 50 | 2.31ms | 402.0µs | 2.24ms | 2.77ms | 3.83ms | 1.98ms | 4.66ms |
| cell_5 | ca-low-spread | 50 | 1.19ms | 125.1µs | 1.16ms | 1.36ms | 1.68ms | 1.06ms | 1.88ms |
| cell_5 | ca-mid-young | 50 | 3.57ms | 145.8µs | 3.58ms | 3.78ms | 3.95ms | 3.30ms | 4.06ms |
| cell_5 | ca-mixed-full-age | 50 | 5.26ms | 196.6µs | 5.24ms | 5.58ms | 5.71ms | 4.94ms | 5.81ms |
| cell_5 | ca-mixed-strata | 50 | 5.34ms | 206.4µs | 5.36ms | 5.71ms | 5.75ms | 4.88ms | 5.76ms |
| cell_5 | la-metro-spread | 50 | 8.98ms | 257.0µs | 8.96ms | 9.34ms | 9.80ms | 8.48ms | 10.13ms |
| cell_5 | many-zips-age-cluster | 50 | 5.52ms | 233.0µs | 5.52ms | 5.84ms | 6.16ms | 5.14ms | 6.38ms |
| cell_5 | multi-state-ca-east | 50 | 12.00ms | 520.1µs | 11.96ms | 12.72ms | 13.49ms | 10.90ms | 13.51ms |
| cell_5 | multi-state-no-ca | 50 | 13.18ms | 583.2µs | 13.24ms | 13.91ms | 14.37ms | 11.66ms | 14.43ms |
| cell_5 | single-zip-many-ages | 50 | 8.69ms | 1.11ms | 8.45ms | 9.08ms | 14.03ms | 8.15ms | 14.34ms |
| cell_5 | tiny-5 | 50 | 1.21ms | 116.0µs | 1.18ms | 1.36ms | 1.64ms | 1.09ms | 1.79ms |


## Batch — per-employee throughput (ns / quoted employee)

Plan.md asks for ms/quoted_employee; reported here in ns for comparability with single-point. Divide by 1e6 for ms.


| cell_name | label | n_emps | n | mean | stddev | p50 | p95 | p99 |
|---|---|---|---|---|---|---|---|---|
| cell_1 | ca-low-spread | 50 | 50 | 285.5µs | 2.6µs | 285.6µs | 290.3µs | 290.7µs |
| cell_1 | ca-mid-young | 50 | 50 | 471.0µs | 37.3µs | 465.2µs | 476.3µs | 607.3µs |
| cell_1 | ca-mixed-full-age | 50 | 50 | 839.4µs | 8.5µs | 838.1µs | 849.8µs | 870.3µs |
| cell_1 | ca-mixed-strata | 50 | 50 | 838.7µs | 6.4µs | 838.3µs | 848.3µs | 855.3µs |
| cell_1 | la-metro-spread | 50 | 50 | 1.53ms | 17.1µs | 1.53ms | 1.57ms | 1.58ms |
| cell_1 | many-zips-age-cluster | 50 | 50 | 856.9µs | 7.9µs | 856.5µs | 870.1µs | 874.3µs |
| cell_1 | multi-state-ca-east | 50 | 50 | 2.67ms | 17.4µs | 2.66ms | 2.70ms | 2.71ms |
| cell_1 | multi-state-no-ca | 50 | 50 | 3.65ms | 238.0µs | 3.62ms | 3.66ms | 4.51ms |
| cell_1 | single-zip-many-ages | 50 | 50 | 1.57ms | 155.1µs | 1.54ms | 1.58ms | 2.21ms |
| cell_1 | tiny-5 | 5 | 50 | 3.55ms | 56.4µs | 3.56ms | 3.61ms | 3.62ms |
| cell_2 | ca-low-spread | 50 | 50 | 25.9µs | 1.8µs | 25.8µs | 28.4µs | 31.6µs |
| cell_2 | ca-mid-young | 50 | 50 | 66.3µs | 3.3µs | 66.1µs | 73.5µs | 75.9µs |
| cell_2 | ca-mixed-full-age | 50 | 50 | 93.4µs | 5.3µs | 92.7µs | 102.8µs | 103.9µs |
| cell_2 | ca-mixed-strata | 50 | 50 | 95.2µs | 4.6µs | 94.8µs | 102.7µs | 108.3µs |
| cell_2 | la-metro-spread | 50 | 50 | 151.8µs | 15.1µs | 148.9µs | 180.4µs | 214.7µs |
| cell_2 | many-zips-age-cluster | 50 | 50 | 92.5µs | 4.5µs | 92.1µs | 100.6µs | 100.8µs |
| cell_2 | multi-state-ca-east | 50 | 50 | 205.4µs | 12.2µs | 206.6µs | 222.2µs | 232.8µs |
| cell_2 | multi-state-no-ca | 50 | 50 | 232.0µs | 6.9µs | 233.6µs | 242.6µs | 243.7µs |
| cell_2 | single-zip-many-ages | 50 | 50 | 141.3µs | 5.3µs | 140.4µs | 147.4µs | 160.8µs |
| cell_2 | tiny-5 | 5 | 50 | 273.2µs | 32.9µs | 259.8µs | 331.1µs | 383.8µs |
| cell_3 | ca-low-spread | 50 | 50 | 38.3µs | 1.7µs | 38.1µs | 40.5µs | 43.1µs |
| cell_3 | ca-mid-young | 50 | 50 | 123.5µs | 3.4µs | 123.5µs | 128.1µs | 133.2µs |
| cell_3 | ca-mixed-full-age | 50 | 50 | 189.9µs | 7.5µs | 189.4µs | 199.8µs | 204.4µs |
| cell_3 | ca-mixed-strata | 50 | 50 | 190.0µs | 8.0µs | 190.6µs | 203.1µs | 204.1µs |
| cell_3 | la-metro-spread | 50 | 50 | 326.9µs | 8.8µs | 329.0µs | 339.9µs | 344.9µs |
| cell_3 | many-zips-age-cluster | 50 | 50 | 211.0µs | 8.2µs | 210.9µs | 222.9µs | 225.9µs |
| cell_3 | multi-state-ca-east | 50 | 50 | 447.9µs | 15.8µs | 448.9µs | 471.9µs | 477.9µs |
| cell_3 | multi-state-no-ca | 50 | 50 | 488.6µs | 8.7µs | 488.8µs | 500.9µs | 504.4µs |
| cell_3 | single-zip-many-ages | 50 | 50 | 307.0µs | 13.8µs | 306.4µs | 322.5µs | 336.9µs |
| cell_3 | tiny-5 | 5 | 50 | 461.8µs | 80.4µs | 448.7µs | 554.3µs | 765.6µs |
| cell_5 | ca-low-spread | 50 | 50 | 23.8µs | 2.5µs | 23.2µs | 27.1µs | 33.5µs |
| cell_5 | ca-mid-young | 50 | 50 | 71.4µs | 2.9µs | 71.6µs | 75.7µs | 78.9µs |
| cell_5 | ca-mixed-full-age | 50 | 50 | 105.2µs | 3.9µs | 104.8µs | 111.7µs | 114.2µs |
| cell_5 | ca-mixed-strata | 50 | 50 | 106.9µs | 4.1µs | 107.2µs | 114.3µs | 114.9µs |
| cell_5 | la-metro-spread | 50 | 50 | 179.6µs | 5.1µs | 179.1µs | 186.8µs | 196.0µs |
| cell_5 | many-zips-age-cluster | 50 | 50 | 110.4µs | 4.7µs | 110.3µs | 116.8µs | 123.2µs |
| cell_5 | multi-state-ca-east | 50 | 50 | 240.0µs | 10.4µs | 239.2µs | 254.4µs | 269.8µs |
| cell_5 | multi-state-no-ca | 50 | 50 | 263.6µs | 11.7µs | 264.9µs | 278.2µs | 287.4µs |
| cell_5 | single-zip-many-ages | 50 | 50 | 173.8µs | 22.1µs | 169.0µs | 181.6µs | 280.7µs |
| cell_5 | tiny-5 | 5 | 50 | 241.5µs | 23.2µs | 236.5µs | 271.9µs | 327.5µs |
