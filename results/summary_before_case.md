# Phase-5 benchmark summary

Per-cell, per-input latency. All times in ns.

Active engine: PG. Cassandra cells (4, 6) pending phase 3.


## Single-point — per cell

| cell_name | n | mean | stddev | p50 | p95 | p99 | min | max |
|---|---|---|---|---|---|---|---|---|
| cell_1 | 3000 | 4.07ms | 2.31ms | 2.69ms | 7.35ms | 7.74ms | 1.89ms | 33.39ms |
| cell_2 | 3000 | 214.1µs | 70.4µs | 190.8µs | 334.5µs | 380.2µs | 102.0µs | 1.04ms |
| cell_3 | 3000 | 287.1µs | 101.4µs | 270.5µs | 455.3µs | 542.0µs | 141.6µs | 860.0µs |
| cell_5 | 3000 | 178.7µs | 39.0µs | 171.0µs | 246.8µs | 287.4µs | 110.0µs | 632.7µs |


## Single-point — per cell × fanout bucket

| cell_name | bucket | n | mean | stddev | p50 | p95 | p99 | min | max |
|---|---|---|---|---|---|---|---|---|---|
| cell_1 | high | 1000 | 7.14ms | 1.15ms | 7.04ms | 7.61ms | 8.58ms | 6.46ms | 33.39ms |
| cell_1 | low | 1000 | 2.29ms | 516.6µs | 2.11ms | 3.74ms | 3.99ms | 1.89ms | 4.50ms |
| cell_1 | mid | 1000 | 2.78ms | 456.3µs | 2.63ms | 4.02ms | 4.21ms | 2.38ms | 4.56ms |
| cell_2 | high | 1000 | 287.7µs | 62.0µs | 274.8µs | 364.7µs | 427.5µs | 194.3µs | 1.04ms |
| cell_2 | low | 1000 | 171.9µs | 47.3µs | 153.5µs | 271.4µs | 321.0µs | 102.0µs | 482.1µs |
| cell_2 | mid | 1000 | 182.8µs | 24.6µs | 176.7µs | 227.3µs | 266.8µs | 145.7µs | 387.0µs |
| cell_3 | high | 1000 | 385.9µs | 46.0µs | 385.9µs | 455.2µs | 520.7µs | 307.8µs | 702.4µs |
| cell_3 | low | 1000 | 209.8µs | 108.7µs | 172.0µs | 509.3µs | 570.2µs | 141.6µs | 860.0µs |
| cell_3 | mid | 1000 | 265.5µs | 27.4µs | 263.3µs | 307.0µs | 349.6µs | 212.0µs | 528.5µs |
| cell_5 | high | 1000 | 211.6µs | 29.0µs | 206.2µs | 265.4µs | 314.9µs | 167.2µs | 376.5µs |
| cell_5 | low | 1000 | 156.7µs | 42.1µs | 142.0µs | 241.9µs | 289.7µs | 110.0µs | 632.7µs |
| cell_5 | mid | 1000 | 167.7µs | 15.8µs | 164.5µs | 201.2µs | 222.0µs | 141.0µs | 253.0µs |


## Batch — per cell

| cell_name | n | mean | stddev | p50 | p95 | p99 | min | max |
|---|---|---|---|---|---|---|---|---|
| cell_1 | 500 | 68.96ms | 53.44ms | 46.09ms | 187.69ms | 190.82ms | 14.56ms | 202.92ms |
| cell_2 | 500 | 5.91ms | 4.92ms | 4.68ms | 11.76ms | 15.22ms | 1.15ms | 64.63ms |
| cell_3 | 500 | 13.32ms | 8.16ms | 11.60ms | 27.45ms | 30.04ms | 1.73ms | 32.64ms |
| cell_5 | 500 | 11.32ms | 6.06ms | 10.95ms | 20.29ms | 22.56ms | 1.52ms | 29.28ms |


## Batch — per cell × census

| cell_name | label | n | mean | stddev | p50 | p95 | p99 | min | max |
|---|---|---|---|---|---|---|---|---|---|
| cell_1 | ca-low-spread | 50 | 15.23ms | 594.1µs | 15.18ms | 15.86ms | 17.49ms | 14.56ms | 18.61ms |
| cell_1 | ca-mid-young | 50 | 27.99ms | 8.23ms | 25.75ms | 44.37ms | 63.86ms | 23.35ms | 64.55ms |
| cell_1 | ca-mixed-full-age | 50 | 45.04ms | 946.4µs | 44.94ms | 46.74ms | 47.39ms | 43.41ms | 47.39ms |
| cell_1 | ca-mixed-strata | 50 | 45.29ms | 851.3µs | 45.14ms | 46.70ms | 47.03ms | 43.95ms | 47.05ms |
| cell_1 | la-metro-spread | 50 | 81.33ms | 2.07ms | 81.08ms | 84.54ms | 87.55ms | 76.67ms | 88.39ms |
| cell_1 | many-zips-age-cluster | 50 | 46.18ms | 1.07ms | 46.17ms | 48.01ms | 48.99ms | 42.22ms | 49.65ms |
| cell_1 | multi-state-ca-east | 50 | 140.27ms | 3.57ms | 139.89ms | 143.50ms | 153.82ms | 132.42ms | 156.13ms |
| cell_1 | multi-state-no-ca | 50 | 188.27ms | 3.16ms | 187.70ms | 192.35ms | 198.41ms | 183.24ms | 202.92ms |
| cell_1 | single-zip-many-ages | 50 | 82.00ms | 2.19ms | 81.83ms | 85.71ms | 86.20ms | 75.48ms | 86.26ms |
| cell_1 | tiny-5 | 50 | 18.02ms | 447.8µs | 18.16ms | 18.70ms | 18.84ms | 17.11ms | 18.87ms |
| cell_2 | ca-low-spread | 50 | 1.23ms | 61.1µs | 1.22ms | 1.34ms | 1.43ms | 1.15ms | 1.51ms |
| cell_2 | ca-mid-young | 50 | 3.14ms | 163.7µs | 3.11ms | 3.49ms | 3.56ms | 2.93ms | 3.57ms |
| cell_2 | ca-mixed-full-age | 50 | 7.11ms | 7.92ms | 4.56ms | 21.05ms | 41.65ms | 3.88ms | 47.08ms |
| cell_2 | ca-mixed-strata | 50 | 4.58ms | 699.9µs | 4.35ms | 6.13ms | 6.87ms | 3.98ms | 6.87ms |
| cell_2 | la-metro-spread | 50 | 7.49ms | 1.56ms | 7.05ms | 10.13ms | 14.25ms | 6.55ms | 15.21ms |
| cell_2 | many-zips-age-cluster | 50 | 4.61ms | 265.9µs | 4.58ms | 5.08ms | 5.33ms | 4.08ms | 5.36ms |
| cell_2 | multi-state-ca-east | 50 | 9.88ms | 558.2µs | 9.80ms | 10.81ms | 11.14ms | 8.81ms | 11.32ms |
| cell_2 | multi-state-no-ca | 50 | 12.81ms | 7.45ms | 11.62ms | 13.58ms | 40.67ms | 10.73ms | 64.63ms |
| cell_2 | single-zip-many-ages | 50 | 6.82ms | 159.6µs | 6.80ms | 7.10ms | 7.25ms | 6.51ms | 7.28ms |
| cell_2 | tiny-5 | 50 | 1.47ms | 201.8µs | 1.37ms | 1.82ms | 2.06ms | 1.25ms | 2.17ms |
| cell_3 | ca-low-spread | 50 | 2.18ms | 241.8µs | 2.21ms | 2.52ms | 2.69ms | 1.73ms | 2.72ms |
| cell_3 | ca-mid-young | 50 | 7.93ms | 568.3µs | 7.93ms | 8.57ms | 9.68ms | 6.68ms | 10.29ms |
| cell_3 | ca-mixed-full-age | 50 | 10.72ms | 1.16ms | 10.98ms | 12.23ms | 12.53ms | 8.25ms | 12.73ms |
| cell_3 | ca-mixed-strata | 50 | 10.56ms | 1.01ms | 10.88ms | 11.93ms | 12.11ms | 8.46ms | 12.18ms |
| cell_3 | la-metro-spread | 50 | 19.37ms | 1.48ms | 19.71ms | 21.37ms | 21.67ms | 16.07ms | 21.74ms |
| cell_3 | many-zips-age-cluster | 50 | 11.72ms | 1.13ms | 11.99ms | 13.18ms | 13.57ms | 8.96ms | 13.83ms |
| cell_3 | multi-state-ca-east | 50 | 24.39ms | 1.92ms | 24.42ms | 27.11ms | 27.66ms | 20.40ms | 27.74ms |
| cell_3 | multi-state-no-ca | 50 | 27.16ms | 2.35ms | 26.94ms | 30.54ms | 31.85ms | 23.47ms | 32.64ms |
| cell_3 | single-zip-many-ages | 50 | 16.68ms | 1.28ms | 16.60ms | 18.68ms | 18.86ms | 14.16ms | 18.99ms |
| cell_3 | tiny-5 | 50 | 2.50ms | 325.5µs | 2.44ms | 2.99ms | 3.50ms | 1.93ms | 3.91ms |
| cell_5 | ca-low-spread | 50 | 6.79ms | 577.9µs | 6.70ms | 7.89ms | 8.72ms | 6.04ms | 9.07ms |
| cell_5 | ca-mid-young | 50 | 5.33ms | 700.4µs | 5.22ms | 6.49ms | 6.94ms | 4.46ms | 7.12ms |
| cell_5 | ca-mixed-full-age | 50 | 11.76ms | 2.68ms | 11.31ms | 13.03ms | 22.89ms | 9.60ms | 29.28ms |
| cell_5 | ca-mixed-strata | 50 | 10.55ms | 670.0µs | 10.59ms | 11.50ms | 12.25ms | 9.33ms | 12.31ms |
| cell_5 | la-metro-spread | 50 | 16.31ms | 1.38ms | 16.36ms | 18.40ms | 19.50ms | 13.87ms | 19.96ms |
| cell_5 | many-zips-age-cluster | 50 | 6.19ms | 253.6µs | 6.19ms | 6.49ms | 6.84ms | 5.48ms | 7.16ms |
| cell_5 | multi-state-ca-east | 50 | 19.62ms | 900.2µs | 19.31ms | 21.21ms | 22.03ms | 18.33ms | 22.55ms |
| cell_5 | multi-state-no-ca | 50 | 19.05ms | 2.59ms | 18.92ms | 24.42ms | 25.15ms | 15.04ms | 25.46ms |
| cell_5 | single-zip-many-ages | 50 | 15.88ms | 408.4µs | 15.74ms | 16.63ms | 17.36ms | 15.46ms | 17.85ms |
| cell_5 | tiny-5 | 50 | 1.78ms | 120.7µs | 1.75ms | 1.96ms | 2.13ms | 1.52ms | 2.14ms |


## Batch — per-employee throughput (ns / quoted employee)

Plan.md asks for ms/quoted_employee; reported here in ns for comparability with single-point. Divide by 1e6 for ms.


| cell_name | label | n_emps | n | mean | stddev | p50 | p95 | p99 |
|---|---|---|---|---|---|---|---|---|
| cell_1 | ca-low-spread | 50 | 50 | 304.6µs | 11.9µs | 303.7µs | 317.2µs | 349.8µs |
| cell_1 | ca-mid-young | 50 | 50 | 559.8µs | 164.6µs | 514.9µs | 887.4µs | 1.28ms |
| cell_1 | ca-mixed-full-age | 50 | 50 | 900.8µs | 18.9µs | 898.7µs | 934.9µs | 947.8µs |
| cell_1 | ca-mixed-strata | 50 | 50 | 905.7µs | 17.0µs | 902.8µs | 934.0µs | 940.6µs |
| cell_1 | la-metro-spread | 50 | 50 | 1.63ms | 41.4µs | 1.62ms | 1.69ms | 1.75ms |
| cell_1 | many-zips-age-cluster | 50 | 50 | 923.7µs | 21.5µs | 923.4µs | 960.1µs | 979.8µs |
| cell_1 | multi-state-ca-east | 50 | 50 | 2.81ms | 71.4µs | 2.80ms | 2.87ms | 3.08ms |
| cell_1 | multi-state-no-ca | 50 | 50 | 3.77ms | 63.2µs | 3.75ms | 3.85ms | 3.97ms |
| cell_1 | single-zip-many-ages | 50 | 50 | 1.64ms | 43.7µs | 1.64ms | 1.71ms | 1.72ms |
| cell_1 | tiny-5 | 5 | 50 | 3.60ms | 89.6µs | 3.63ms | 3.74ms | 3.77ms |
| cell_2 | ca-low-spread | 50 | 50 | 24.5µs | 1.2µs | 24.3µs | 26.7µs | 28.7µs |
| cell_2 | ca-mid-young | 50 | 50 | 62.7µs | 3.3µs | 62.2µs | 69.7µs | 71.2µs |
| cell_2 | ca-mixed-full-age | 50 | 50 | 142.2µs | 158.3µs | 91.2µs | 421.1µs | 832.9µs |
| cell_2 | ca-mixed-strata | 50 | 50 | 91.6µs | 14.0µs | 87.0µs | 122.6µs | 137.5µs |
| cell_2 | la-metro-spread | 50 | 50 | 149.8µs | 31.2µs | 141.0µs | 202.7µs | 285.0µs |
| cell_2 | many-zips-age-cluster | 50 | 50 | 92.1µs | 5.3µs | 91.7µs | 101.6µs | 106.6µs |
| cell_2 | multi-state-ca-east | 50 | 50 | 197.5µs | 11.2µs | 195.9µs | 216.2µs | 222.8µs |
| cell_2 | multi-state-no-ca | 50 | 50 | 256.2µs | 149.1µs | 232.4µs | 271.6µs | 813.5µs |
| cell_2 | single-zip-many-ages | 50 | 50 | 136.4µs | 3.2µs | 136.0µs | 141.9µs | 145.0µs |
| cell_2 | tiny-5 | 5 | 50 | 293.3µs | 40.4µs | 274.1µs | 365.0µs | 411.9µs |
| cell_3 | ca-low-spread | 50 | 50 | 43.5µs | 4.8µs | 44.2µs | 50.4µs | 53.8µs |
| cell_3 | ca-mid-young | 50 | 50 | 158.7µs | 11.4µs | 158.6µs | 171.4µs | 193.6µs |
| cell_3 | ca-mixed-full-age | 50 | 50 | 214.3µs | 23.2µs | 219.6µs | 244.7µs | 250.5µs |
| cell_3 | ca-mixed-strata | 50 | 50 | 211.3µs | 20.2µs | 217.6µs | 238.5µs | 242.2µs |
| cell_3 | la-metro-spread | 50 | 50 | 387.4µs | 29.5µs | 394.3µs | 427.3µs | 433.5µs |
| cell_3 | many-zips-age-cluster | 50 | 50 | 234.4µs | 22.7µs | 239.8µs | 263.6µs | 271.4µs |
| cell_3 | multi-state-ca-east | 50 | 50 | 487.7µs | 38.4µs | 488.5µs | 542.1µs | 553.2µs |
| cell_3 | multi-state-no-ca | 50 | 50 | 543.3µs | 47.1µs | 538.7µs | 610.9µs | 637.0µs |
| cell_3 | single-zip-many-ages | 50 | 50 | 333.5µs | 25.6µs | 332.0µs | 373.6µs | 377.2µs |
| cell_3 | tiny-5 | 5 | 50 | 500.5µs | 65.1µs | 487.1µs | 598.6µs | 700.6µs |
| cell_5 | ca-low-spread | 50 | 50 | 135.7µs | 11.6µs | 134.0µs | 157.8µs | 174.4µs |
| cell_5 | ca-mid-young | 50 | 50 | 106.5µs | 14.0µs | 104.3µs | 129.7µs | 138.7µs |
| cell_5 | ca-mixed-full-age | 50 | 50 | 235.3µs | 53.6µs | 226.3µs | 260.6µs | 457.9µs |
| cell_5 | ca-mixed-strata | 50 | 50 | 210.9µs | 13.4µs | 211.7µs | 229.9µs | 244.9µs |
| cell_5 | la-metro-spread | 50 | 50 | 326.2µs | 27.6µs | 327.2µs | 368.0µs | 390.0µs |
| cell_5 | many-zips-age-cluster | 50 | 50 | 123.8µs | 5.1µs | 123.8µs | 129.9µs | 136.9µs |
| cell_5 | multi-state-ca-east | 50 | 50 | 392.3µs | 18.0µs | 386.2µs | 424.2µs | 440.5µs |
| cell_5 | multi-state-no-ca | 50 | 50 | 380.9µs | 51.9µs | 378.4µs | 488.4µs | 503.1µs |
| cell_5 | single-zip-many-ages | 50 | 50 | 317.7µs | 8.2µs | 314.8µs | 332.6µs | 347.2µs |
| cell_5 | tiny-5 | 5 | 50 | 355.7µs | 24.1µs | 350.8µs | 392.8µs | 425.9µs |
