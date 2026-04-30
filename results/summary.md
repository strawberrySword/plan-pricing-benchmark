# Phase-5 benchmark summary

Per-cell, per-input latency. All times in ns.

Active engine: PG. Cassandra cells (4, 6) pending phase 3.


## Single-point — per cell

| cell_name | n | mean | stddev | p50 | p95 | p99 | min | max |
|---|---|---|---|---|---|---|---|---|
| cell_1 | 3000 | 4.18ms | 2.45ms | 2.76ms | 7.47ms | 7.82ms | 1.91ms | 32.83ms |
| cell_2 | 3000 | 222.9µs | 69.9µs | 211.6µs | 322.2µs | 418.3µs | 98.5µs | 1.25ms |
| cell_3 | 3000 | 181.7µs | 57.6µs | 174.8µs | 257.4µs | 334.0µs | 86.8µs | 1.17ms |
| cell_5 | 3000 | 219.4µs | 56.0µs | 210.0µs | 302.3µs | 366.3µs | 138.2µs | 1.48ms |


## Single-point — per cell × fanout bucket

| cell_name | bucket | n | mean | stddev | p50 | p95 | p99 | min | max |
|---|---|---|---|---|---|---|---|---|---|
| cell_1 | high | 1000 | 7.35ms | 1.54ms | 7.19ms | 7.65ms | 13.10ms | 6.54ms | 32.83ms |
| cell_1 | low | 1000 | 2.34ms | 496.9µs | 2.18ms | 3.76ms | 3.98ms | 1.91ms | 4.56ms |
| cell_1 | mid | 1000 | 2.86ms | 494.9µs | 2.69ms | 4.15ms | 4.32ms | 2.33ms | 4.79ms |
| cell_2 | high | 1000 | 279.0µs | 31.4µs | 273.7µs | 332.5µs | 388.0µs | 224.4µs | 491.9µs |
| cell_2 | low | 1000 | 184.9µs | 75.7µs | 164.4µs | 326.5µs | 524.7µs | 98.5µs | 877.0µs |
| cell_2 | mid | 1000 | 204.7µs | 55.1µs | 197.1µs | 265.5µs | 334.3µs | 123.1µs | 1.25ms |
| cell_3 | high | 1000 | 208.5µs | 51.4µs | 201.8µs | 271.8µs | 331.7µs | 123.1µs | 1.17ms |
| cell_3 | low | 1000 | 160.6µs | 51.6µs | 147.1µs | 241.2µs | 329.8µs | 86.8µs | 649.5µs |
| cell_3 | mid | 1000 | 176.1µs | 58.8µs | 166.1µs | 246.9µs | 443.2µs | 105.8µs | 961.6µs |
| cell_5 | high | 1000 | 266.6µs | 62.1µs | 255.8µs | 333.2µs | 436.4µs | 186.8µs | 1.48ms |
| cell_5 | low | 1000 | 187.9µs | 35.4µs | 177.5µs | 261.5µs | 303.3µs | 138.2µs | 418.0µs |
| cell_5 | mid | 1000 | 203.8µs | 29.1µs | 198.4µs | 246.2µs | 276.1µs | 138.9µs | 756.5µs |


## Batch — per cell

| cell_name | n | mean | stddev | p50 | p95 | p99 | min | max |
|---|---|---|---|---|---|---|---|---|
| cell_1 | 500 | 64.66ms | 51.48ms | 42.21ms | 179.35ms | 183.57ms | 13.80ms | 212.50ms |
| cell_2 | 500 | 5.53ms | 3.30ms | 4.58ms | 11.53ms | 12.06ms | 1.13ms | 12.63ms |
| cell_3 | 500 | 3.67ms | 2.12ms | 3.04ms | 7.38ms | 7.62ms | 697.6µs | 8.20ms |
| cell_5 | 500 | 5.80ms | 3.48ms | 4.92ms | 11.73ms | 12.13ms | 1.01ms | 12.46ms |


## Batch — per cell × census

| cell_name | label | n | mean | stddev | p50 | p95 | p99 | min | max |
|---|---|---|---|---|---|---|---|---|---|
| cell_1 | ca-low-spread | 50 | 14.14ms | 228.7µs | 14.11ms | 14.52ms | 14.92ms | 13.80ms | 15.22ms |
| cell_1 | ca-mid-young | 50 | 23.32ms | 384.6µs | 23.23ms | 24.00ms | 24.22ms | 22.63ms | 24.36ms |
| cell_1 | ca-mixed-full-age | 50 | 42.00ms | 2.00ms | 41.62ms | 42.48ms | 50.65ms | 40.96ms | 55.13ms |
| cell_1 | ca-mixed-strata | 50 | 41.41ms | 418.3µs | 41.35ms | 42.39ms | 42.52ms | 40.70ms | 42.54ms |
| cell_1 | la-metro-spread | 50 | 75.63ms | 685.8µs | 75.52ms | 76.76ms | 77.93ms | 74.78ms | 78.87ms |
| cell_1 | many-zips-age-cluster | 50 | 42.85ms | 1.96ms | 42.47ms | 43.11ms | 52.31ms | 41.61ms | 52.83ms |
| cell_1 | multi-state-ca-east | 50 | 132.32ms | 696.8µs | 132.26ms | 133.33ms | 134.33ms | 130.86ms | 135.14ms |
| cell_1 | multi-state-no-ca | 50 | 181.16ms | 6.17ms | 179.43ms | 184.24ms | 209.98ms | 177.43ms | 212.50ms |
| cell_1 | single-zip-many-ages | 50 | 76.54ms | 2.20ms | 76.07ms | 77.20ms | 86.07ms | 74.97ms | 90.74ms |
| cell_1 | tiny-5 | 50 | 17.23ms | 248.5µs | 17.25ms | 17.58ms | 17.91ms | 16.75ms | 17.93ms |
| cell_2 | ca-low-spread | 50 | 1.23ms | 69.6µs | 1.21ms | 1.34ms | 1.45ms | 1.13ms | 1.53ms |
| cell_2 | ca-mid-young | 50 | 3.20ms | 147.5µs | 3.17ms | 3.48ms | 3.62ms | 2.92ms | 3.67ms |
| cell_2 | ca-mixed-full-age | 50 | 4.38ms | 180.7µs | 4.36ms | 4.66ms | 4.78ms | 4.11ms | 4.83ms |
| cell_2 | ca-mixed-strata | 50 | 4.47ms | 285.2µs | 4.42ms | 4.99ms | 5.30ms | 3.88ms | 5.41ms |
| cell_2 | la-metro-spread | 50 | 7.17ms | 225.6µs | 7.14ms | 7.53ms | 7.85ms | 6.81ms | 8.05ms |
| cell_2 | many-zips-age-cluster | 50 | 4.61ms | 219.5µs | 4.63ms | 4.91ms | 5.14ms | 4.19ms | 5.26ms |
| cell_2 | multi-state-ca-east | 50 | 10.28ms | 488.8µs | 10.25ms | 11.07ms | 11.19ms | 9.04ms | 11.24ms |
| cell_2 | multi-state-no-ca | 50 | 11.56ms | 374.6µs | 11.54ms | 12.24ms | 12.56ms | 10.96ms | 12.63ms |
| cell_2 | single-zip-many-ages | 50 | 7.04ms | 179.4µs | 7.04ms | 7.35ms | 7.52ms | 6.72ms | 7.61ms |
| cell_2 | tiny-5 | 50 | 1.40ms | 128.0µs | 1.36ms | 1.63ms | 1.78ms | 1.22ms | 1.92ms |
| cell_3 | ca-low-spread | 50 | 831.6µs | 41.3µs | 827.8µs | 898.0µs | 938.8µs | 737.6µs | 968.2µs |
| cell_3 | ca-mid-young | 50 | 2.23ms | 95.2µs | 2.22ms | 2.38ms | 2.43ms | 2.02ms | 2.44ms |
| cell_3 | ca-mixed-full-age | 50 | 2.95ms | 104.1µs | 2.95ms | 3.13ms | 3.15ms | 2.74ms | 3.16ms |
| cell_3 | ca-mixed-strata | 50 | 2.96ms | 99.0µs | 2.95ms | 3.13ms | 3.16ms | 2.74ms | 3.18ms |
| cell_3 | la-metro-spread | 50 | 5.14ms | 326.9µs | 5.10ms | 5.38ms | 6.37ms | 4.77ms | 7.13ms |
| cell_3 | many-zips-age-cluster | 50 | 3.06ms | 102.5µs | 3.06ms | 3.22ms | 3.35ms | 2.85ms | 3.40ms |
| cell_3 | multi-state-ca-east | 50 | 6.25ms | 174.5µs | 6.28ms | 6.48ms | 6.58ms | 5.74ms | 6.67ms |
| cell_3 | multi-state-no-ca | 50 | 7.38ms | 234.6µs | 7.38ms | 7.82ms | 8.09ms | 6.97ms | 8.20ms |
| cell_3 | single-zip-many-ages | 50 | 5.14ms | 132.8µs | 5.14ms | 5.32ms | 5.48ms | 4.82ms | 5.53ms |
| cell_3 | tiny-5 | 50 | 757.4µs | 42.7µs | 747.1µs | 844.7µs | 879.6µs | 697.6µs | 897.5µs |
| cell_5 | ca-low-spread | 50 | 1.11ms | 46.7µs | 1.10ms | 1.20ms | 1.22ms | 1.02ms | 1.22ms |
| cell_5 | ca-mid-young | 50 | 3.23ms | 115.7µs | 3.22ms | 3.40ms | 3.52ms | 2.98ms | 3.59ms |
| cell_5 | ca-mixed-full-age | 50 | 4.76ms | 193.0µs | 4.77ms | 5.06ms | 5.12ms | 4.31ms | 5.18ms |
| cell_5 | ca-mixed-strata | 50 | 4.77ms | 199.9µs | 4.75ms | 5.11ms | 5.24ms | 4.39ms | 5.31ms |
| cell_5 | la-metro-spread | 50 | 7.96ms | 208.0µs | 7.98ms | 8.24ms | 8.44ms | 7.48ms | 8.59ms |
| cell_5 | many-zips-age-cluster | 50 | 4.95ms | 197.8µs | 4.93ms | 5.28ms | 5.35ms | 4.50ms | 5.41ms |
| cell_5 | multi-state-ca-east | 50 | 10.79ms | 288.3µs | 10.74ms | 11.27ms | 11.36ms | 10.09ms | 11.40ms |
| cell_5 | multi-state-no-ca | 50 | 11.76ms | 288.0µs | 11.74ms | 12.32ms | 12.43ms | 11.19ms | 12.46ms |
| cell_5 | single-zip-many-ages | 50 | 7.46ms | 154.7µs | 7.46ms | 7.77ms | 7.86ms | 7.17ms | 7.87ms |
| cell_5 | tiny-5 | 50 | 1.18ms | 130.7µs | 1.15ms | 1.35ms | 1.65ms | 1.01ms | 1.86ms |


## Batch — per-employee throughput (ns / quoted employee)

Plan.md asks for ms/quoted_employee; reported here in ns for comparability with single-point. Divide by 1e6 for ms.


| cell_name | label | n_emps | n | mean | stddev | p50 | p95 | p99 |
|---|---|---|---|---|---|---|---|---|
| cell_1 | ca-low-spread | 50 | 50 | 282.8µs | 4.6µs | 282.2µs | 290.3µs | 298.5µs |
| cell_1 | ca-mid-young | 50 | 50 | 466.4µs | 7.7µs | 464.6µs | 480.0µs | 484.4µs |
| cell_1 | ca-mixed-full-age | 50 | 50 | 840.1µs | 40.0µs | 832.5µs | 849.5µs | 1.01ms |
| cell_1 | ca-mixed-strata | 50 | 50 | 828.1µs | 8.4µs | 826.9µs | 847.8µs | 850.5µs |
| cell_1 | la-metro-spread | 50 | 50 | 1.51ms | 13.7µs | 1.51ms | 1.54ms | 1.56ms |
| cell_1 | many-zips-age-cluster | 50 | 50 | 857.0µs | 39.3µs | 849.4µs | 862.1µs | 1.05ms |
| cell_1 | multi-state-ca-east | 50 | 50 | 2.65ms | 13.9µs | 2.65ms | 2.67ms | 2.69ms |
| cell_1 | multi-state-no-ca | 50 | 50 | 3.62ms | 123.4µs | 3.59ms | 3.68ms | 4.20ms |
| cell_1 | single-zip-many-ages | 50 | 50 | 1.53ms | 44.0µs | 1.52ms | 1.54ms | 1.72ms |
| cell_1 | tiny-5 | 5 | 50 | 3.45ms | 49.7µs | 3.45ms | 3.52ms | 3.58ms |
| cell_2 | ca-low-spread | 50 | 50 | 24.6µs | 1.4µs | 24.3µs | 26.8µs | 28.9µs |
| cell_2 | ca-mid-young | 50 | 50 | 64.0µs | 3.0µs | 63.4µs | 69.5µs | 72.4µs |
| cell_2 | ca-mixed-full-age | 50 | 50 | 87.6µs | 3.6µs | 87.2µs | 93.2µs | 95.5µs |
| cell_2 | ca-mixed-strata | 50 | 50 | 89.3µs | 5.7µs | 88.4µs | 99.9µs | 105.9µs |
| cell_2 | la-metro-spread | 50 | 50 | 143.3µs | 4.5µs | 142.8µs | 150.6µs | 157.1µs |
| cell_2 | many-zips-age-cluster | 50 | 50 | 92.2µs | 4.4µs | 92.5µs | 98.2µs | 102.7µs |
| cell_2 | multi-state-ca-east | 50 | 50 | 205.6µs | 9.8µs | 204.9µs | 221.4µs | 223.8µs |
| cell_2 | multi-state-no-ca | 50 | 50 | 231.2µs | 7.5µs | 230.7µs | 244.8µs | 251.1µs |
| cell_2 | single-zip-many-ages | 50 | 50 | 140.8µs | 3.6µs | 140.7µs | 147.1µs | 150.4µs |
| cell_2 | tiny-5 | 5 | 50 | 279.3µs | 25.6µs | 272.0µs | 325.8µs | 355.8µs |
| cell_3 | ca-low-spread | 50 | 50 | 16.6µs | 827ns | 16.6µs | 18.0µs | 18.8µs |
| cell_3 | ca-mid-young | 50 | 50 | 44.5µs | 1.9µs | 44.4µs | 47.6µs | 48.6µs |
| cell_3 | ca-mixed-full-age | 50 | 50 | 59.0µs | 2.1µs | 59.1µs | 62.6µs | 63.1µs |
| cell_3 | ca-mixed-strata | 50 | 50 | 59.1µs | 2.0µs | 59.0µs | 62.7µs | 63.3µs |
| cell_3 | la-metro-spread | 50 | 50 | 102.9µs | 6.5µs | 101.9µs | 107.5µs | 127.4µs |
| cell_3 | many-zips-age-cluster | 50 | 50 | 61.2µs | 2.0µs | 61.1µs | 64.5µs | 66.9µs |
| cell_3 | multi-state-ca-east | 50 | 50 | 125.1µs | 3.5µs | 125.5µs | 129.7µs | 131.6µs |
| cell_3 | multi-state-no-ca | 50 | 50 | 147.7µs | 4.7µs | 147.7µs | 156.4µs | 161.8µs |
| cell_3 | single-zip-many-ages | 50 | 50 | 102.7µs | 2.7µs | 102.9µs | 106.4µs | 109.5µs |
| cell_3 | tiny-5 | 5 | 50 | 151.5µs | 8.5µs | 149.4µs | 168.9µs | 175.9µs |
| cell_5 | ca-low-spread | 50 | 50 | 22.1µs | 934ns | 22.0µs | 24.0µs | 24.5µs |
| cell_5 | ca-mid-young | 50 | 50 | 64.7µs | 2.3µs | 64.5µs | 68.0µs | 70.3µs |
| cell_5 | ca-mixed-full-age | 50 | 50 | 95.1µs | 3.9µs | 95.3µs | 101.3µs | 102.5µs |
| cell_5 | ca-mixed-strata | 50 | 50 | 95.4µs | 4.0µs | 95.0µs | 102.1µs | 104.8µs |
| cell_5 | la-metro-spread | 50 | 50 | 159.2µs | 4.2µs | 159.5µs | 164.8µs | 168.8µs |
| cell_5 | many-zips-age-cluster | 50 | 50 | 98.9µs | 4.0µs | 98.6µs | 105.7µs | 107.0µs |
| cell_5 | multi-state-ca-east | 50 | 50 | 215.8µs | 5.8µs | 214.8µs | 225.4µs | 227.3µs |
| cell_5 | multi-state-no-ca | 50 | 50 | 235.2µs | 5.8µs | 234.7µs | 246.4µs | 248.5µs |
| cell_5 | single-zip-many-ages | 50 | 50 | 149.2µs | 3.1µs | 149.2µs | 155.5µs | 157.2µs |
| cell_5 | tiny-5 | 5 | 50 | 236.9µs | 26.1µs | 230.6µs | 270.3µs | 330.4µs |
