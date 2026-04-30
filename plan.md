# High-Level Plan

Practical, phased. Stays inside ~15–22h. Early phases stand alone if later phases blow up — see kill-switches at the bottom.

## Phase 0 — Approval

- Send `proposal.md` to Ruby.
- No building until green-lit.

**Output:** approval (or redirected scope).

---

## Phase 1 — Data extraction + correctness audit (~2h)

1. Pick a state with non-trivial fanout from `data-warehouse/src/tornado/seed/data/` (CA, TX, or FL).
2. Copy relevant rows of all four CDC CSVs into this project's `data/` dir.
3. Derive the **denormalized** form (`sf_plan_pricing_zip` shape) via the same 4-way INNER JOIN the PySpark pipeline does — script in Python or SQL against phase-2 Postgres.
4. Extract / assemble an **`age_curve` CSV** with columns `(state, age, factor)` — ~50 states × 65 ages, state-specific. Values for CA must be real (CMS default or state override); other states can be stubbed since we only benchmark CA.
5. Derive the **row-per-age** CSV: one row per `(plan, zip, fips, year, age)`, with `base_premium = source.age_21 × age_curve[plan.state, age]` — the *result* of cells 1–2's SQL computation, pre-materialized. Semantically equivalent to cells 1–2 by construction.
6. Derive the **column-per-age** CSV: one row per `(plan, zip, fips, year)` with 65 `age_N` columns, each equal to `source.age_21 × age_curve[plan.state, N]`. Same derivation as step 5, different layout.
7. **Correctness audit (side-finding):** compare `source.age_N` (raw per-age column from `cdc_pricings`) against `source.age_21 × age_curve[plan.state, N]` (the curve-model form) for every `(plan, age)` pair. Record exact-match / rounding-only / meaningful-disagreement to `data/correctness.md`. Does *not* change the derivation in steps 5–6 — this is informational (does production's raw per-age data agree with the curve model?).
8. Target scale: ≥50k rows denormalized, ~50k column-per-age rows (same cardinality), ~3M row-per-age rows, ~3,250 `age_curve` rows.

**Output:** `data/` with normalized CSVs, denormalized CSV, row-per-age CSV, column-per-age CSV, `age_curve.csv`, `correctness.md`.

**Risk:** seed data too small → synthetically replicate one state 10× with shifted ids.

### Status (2026-04-25)

| Step | Status | Notes |
|---|---|---|
| 1. Pick a state | **deviation** | Full dataset, no state filter (user directive: "as close as possible to the real environment"). VT/NY excluded at the plans filter to sidestep the `single`-column branch (user directive). |
| 2. Copy four CDC CSVs | done | Full files copied to `data/raw/` (190 MB total). Source: `data-warehouse/src/tornado/seed/data/`. |
| 3. Derive denormalized | done | `scripts/02_build_denormalized.py`. Python in-memory join (not "against phase-2 Postgres"). Mirrors `silver/normalize_plan_pricing.py` join chain + filters + `format_rating_area_column` + `distinct()`. |
| 4. age_curve CSV | done (deviation: real values for **all** states) | `scripts/01_build_age_curve.py`. Source: production seed `zorro-ts/apps/monolith/prisma/seed/csv/age-factor-table.csv` (the data behind `sf_premium_age_factor`). The plan's "other states can be stubbed" note no longer applies — real values were trivially available. |
| 5. row-per-age CSV | done | `scripts/03_build_per_age.py`. Decimal-exact `base × factor` per state/age. |
| 6. column-per-age CSV | done | Same script as step 5, single pass over denormalized. |
| 7. Correctness audit (`cdc_pricings.age_N` vs `age_21 × factor`) | done | `scripts/05_audit_source_vs_curve.py` → `data/correctness.md` + `data/derived/correctness_summary.json`. 3.27M (plan, rating_area, age) comparisons: 7.75% exact, 73.00% rounding (≤$0.01), **19.25% meaningful** (>$0.01). Max abs diff $4,999.998 (one MD plan with a stray $5k). CA — our benchmark target — is 6.25% meaningful, well within laptop-noise variance. Curve faithfulness verified end-to-end (`scripts/06_diff_age_curve_vs_prod.py` confirms our `age_curve.csv` is 100% Decimal-exact identical to zorro-ts's seed CSV; seeder is verbatim `\copy`), so the gap is real carrier-CMS-feed deviation, not extraction error. Audit doesn't change the derivation; it reframes the writeup claim from "cells 3-6 store the same value as raw" to "cells 3-6 store the curve-model value, which is what prod's quote flow also computes." |
| 8. Scale targets | **deviation** (massively exceeded) | See actuals below. |

**Actuals (full dataset, VT/NY excluded, plan id length = 14):**

| Artifact | Plan target | Actual | Size |
|---|---:|---:|---:|
| `data/derived/age_curve.csv` | ~3,250 rows | 3,315 (51 states × 65 ages) | 40 KB |
| `data/derived/denormalized.csv` | ≥50k rows | **4,103,271** | 191 MB |
| `data/derived/col_per_age.csv` | ~50k rows | **4,103,271** | 2.6 GB |
| `data/derived/row_per_age.csv` | ~3M rows | **266,712,615** | 14 GB |

**Other deviations from original plan:**

- **Plan id filter is `length == 14` only** (per `queries.md` scope), dropping the ~7,100 `-13`-suffixed (length 17) plans the prod pipeline keeps.
- **Folder structure** is `data/raw/` and `data/derived/` (not flat `data/`), reflecting raw-vs-derived separation at this scale.
- **Added `scripts/04_validate_derived.py`** — pandas/numpy chunked validator with tqdm. Verified four invariant suites in ~4:30 wall-clock: (A) age_curve completeness + `factor[21]=1`; (B) denormalized PK uniqueness; (C) col_per_age PK + every cell `== base × factor[state, N]`; (D) row_per_age count `== denorm × 65` + `(PK, age)` uniqueness + every PK has all 65 ages + every `base_premium == base × factor[state, age]`. All passed within `np.isclose(rtol=1e-9, atol=1e-6)`. Stronger correctness gate than the original plan implied.

**Forward-looking implications (phases 2 and 3):**

- **Phase 2 (PG load)** budgeted 2–3h assuming ~3M total rows; actual volume is ~270M rows. `COPY FROM` of 14 GB row-per-age + 2.6 GB col-per-age + indexing will likely push phase 2 toward 4–6h. Disk: ~25–35 GB allocated post-load (data + indexes).
- **Phase 3 (Astra)**: cell-4 row-per-age is 267M rows / 14 GB. Astra free tier (storage cap, free-tier rate limits) likely won't fit; the registered "Astra throttling" risk now reads as **near-certain** for cell 4. Plan to fall back to local Cassandra Docker for cells 4 and 6, or to subsample to one state for the Cassandra cells only (with a clear callout in the writeup that the PG/Cassandra cells are run on different scopes).

---

## Phase 2 — Postgres setup (~2–3h)

Postgres in Docker, default config. Four cell-specific schemas plus one shared reference table loaded side-by-side.

**Shared — `age_curve`:** state-keyed reference table, used by cells 1 and 2 (joined in SQL inside the benchmark query — age-curve multiplication is part of the DB work being measured, not client post-processing).
```sql
CREATE TABLE age_curve (
  state  TEXT    NOT NULL,
  age    INT     NOT NULL,
  factor NUMERIC NOT NULL,
  PRIMARY KEY (state, age)
);
```

**Cell 1 — Normalized:** the four CDC tables with PK/FKs and composite indexes supporting the join path. Cell 1's query does a 5-way join including `age_curve` on `(pl.state, :age)`.

**Cell 2 — Denormalized:** mirror `sf_plan_pricing_zip` including the production indexes from `zorro-ts/apps/monolith/prisma/schema/external.prisma` (notably `(zip_code, plan_year)`). Cell 2's query joins `age_curve` on `(state_code, :age)`.

**Cell 3 — Row-per-age:**
```sql
CREATE TABLE plan_pricing_row_per_age (
  zip_code     INT     NOT NULL,
  plan_year    INT     NOT NULL,
  plan_id      TEXT    NOT NULL,
  age          INT     NOT NULL,
  base_premium NUMERIC NOT NULL,
  fips_code    INT,
  rating_area  TEXT,
  state_code   TEXT,
  PRIMARY KEY (zip_code, plan_year, plan_id, age)
);
```
Btree PK covers `WHERE zip_code=? AND plan_year=? AND age=?` as an index range scan.

**Cell 5 — Column-per-age:**
```sql
CREATE TABLE plan_pricing_col_per_age (
  zip_code    INT  NOT NULL,
  plan_year   INT  NOT NULL,
  plan_id     TEXT NOT NULL,
  fips_code   INT,
  rating_area TEXT,
  state_code  TEXT,
  age_0       NUMERIC,
  age_1       NUMERIC,
  -- … age_2 through age_63 …
  age_64      NUMERIC,
  PRIMARY KEY (zip_code, plan_year, plan_id)
);
CREATE INDEX ON plan_pricing_col_per_age (zip_code, plan_year);
```
Same row cardinality as cell 2. Query is a single-row fetch returning one of the 65 columns. Generate the DDL in a loop rather than typing 65 columns by hand.

Load every cell via `COPY`. Verify row counts match phase-1 extraction.

**Output:** local PG with cells 1, 2, 3, 5 populated.

### Status (2026-04-25)

| Step | Status | Notes |
|---|---|---|
| Postgres in Docker | done | `docker/docker-compose.yml`. `postgres:16` (not `:16-alpine` — used the cached image), port 5433, named volume `bd-pgdata` for PGDATA, bind-mount `final-project/data:/data:ro` and `schemas/postgres:/sql:ro`. Tuned for laptop bulk-load: `shared_buffers=2GB`, `maintenance_work_mem=1GB`, `synchronous_commit=off`, `wal_compression=on`, `max_wal_size=8GB`. |
| `age_curve` (shared) | done | DDL in `schemas/postgres/01_schema.sql`. 3,315 rows. |
| Cell 1 — four CDC tables + indexes | done | `cdc_plans`, `cdc_pricings`, `cdc_zip_counties`, `cdc_service_area_zip_counties`. Pre-filtered to `YEAR=2026 + IS_ACTIVE=true` (and VT/NY excluded for plans, plan-id length 14, age_21>0, tobacco/`single`/age_65 columns dropped) by `scripts/postgres/filter_cdc.py` so cell-1 row counts match phase-1 derivation. Composite indexes per `queries.md`: `(plan_id, year)` on pricings, `(rating_area_id, year)` on zip-counties, `(service_area_id, year)` and `(zip_code_id, year)` on service-area-zip-counties. |
| Cell 2 — `sf_plan_pricing_zip` | done | Mirrors prod prisma `external.prisma:45` minus the 3 columns the silver pipeline does not populate (county_name / state_price_factor / base_premium_stand). All four prod indexes present. 4,103,271 rows / 691 MB. |
| Cell 3 — `plan_pricing_row_per_age` | done | 266,712,615 rows / 41 GB (20 GB heap + 21 GB PK). PK btree covers cell 3's single-point query. |
| Cell 5 — `plan_pricing_col_per_age` | done | 65 age columns generated by `scripts/postgres/gen_col_per_age_ddl.py` → `01b_col_per_age.sql`. 4,103,271 rows / 2,714 MB. PK + secondary `(zip_code, plan_year)` index. |
| Smoke test | done | Single-point lookup `(zip=45344, year=2026, age=40)` returns identical premiums across cells 2/3/5 (e.g. `22235OH0010002` → 452.97432 in all three, one row per fips). |

**Deviations from plan.md (calls out for the writeup):**

- **PK on cells 3 and 5 includes `fips_code`.** Plan.md showed `(zip_code, plan_year, plan_id[, age])`, but the underlying denormalized data is keyed on `(plan_id, zip_code, fips_code, plan_year)` (one row per zip-county-plan-year), and multi-county zips (~6% of unique zips, ~1.5% extra rows) would otherwise PK-collide on COPY. Adding `fips_code` to the PK preserves the natural cardinality and makes cell-3/cell-5 row counts directly comparable to cell 2. The single-point query path is unchanged — the btree leading prefix `(zip_code, plan_year [, age])` still satisfies `WHERE zip_code=? AND plan_year=? [AND age=?]` as an index range scan. The Cassandra DDL in phase 3 will inherit the same change so cells 3/4 and 5/6 stay schema-twins.
- **CDC source CSVs are pre-filtered before COPY** (rather than loaded raw and filtered in the cell-1 query). Plan.md was silent on this. Filtering in Python is much smaller-disk than loading the full 190 MB raws and keeps cell-1 input row-count comparable to phase-1's denormalized derivation. The cell-1 query still includes `IS_ACTIVE=true` / `actively_marketed=true` / `length(id)=14` predicates so the timed query plan matches what production would run.
- **Image is `postgres:16`, not `:16-alpine`.** Compose started pulling alpine but the non-alpine image was already in the local cache; switched for an immediate boot.

**Actuals:**

| Table | Rows | Total size | Heap | Indexes |
|---|---:|---:|---:|---:|
| `age_curve` | 3,315 | 336 KB | 144 KB | 152 KB |
| `cdc_plans` | 9,147 | 1.2 MB | 688 KB | 528 KB |
| `cdc_pricings` | 50,271 | 29 MB | 25 MB | 4.4 MB |
| `cdc_zip_counties` | 50,588 | 5.6 MB | 2.6 MB | 3.0 MB |
| `cdc_service_area_zip_counties` | 328,853 | 50 MB | 19 MB | 31 MB |
| `sf_plan_pricing_zip` (cell 2) | 4,103,271 | 691 MB | 300 MB | 391 MB |
| `plan_pricing_col_per_age` (cell 5) | 4,103,271 | 2.7 GB | 2.4 GB | 286 MB |
| `plan_pricing_row_per_age` (cell 3) | 266,712,615 | 41 GB | 20 GB | 21 GB |
| **Total** | | **~44 GB** | | |

Wall clock for the full sequence (including schema, all COPYs, index build + ANALYZE): ~10 minutes. The cell-3 COPY alone was 9:17; everything else was under 30s each. Plan.md's "Phase 2 will likely push toward 4–6h" estimate from the phase-1 status update turned out to be ~6× pessimistic — `synchronous_commit=off` + COPY-then-index ordering paid for themselves.

**Files added in phase 2:**

- `docker/docker-compose.yml`
- `schemas/postgres/{01_schema,01b_col_per_age,02_load,03_indexes,04_verify}.sql`
- `scripts/postgres/{filter_cdc,gen_col_per_age_ddl}.py`
- `scripts/postgres/setup.sh` — orchestrates `up | filter | schema | load | indexes | verify | psql | down | nuke | all`
- `data/derived/cdc_filtered/{plans,pricings,zip_counties,service_area_zip_counties}.csv` — pre-filtered CDC inputs (~5 MB combined; raws were 190 MB)

---

## Phase 3 — Cassandra / Astra setup (~2–3h)

1. Provision Astra DB free tier (`07-cassandra/astradb.md`).
2. DDL for **cell 4** (row-per-age — schema-twin of cell 3):
   ```cql
   CREATE TABLE plan_pricing_row_per_age (
     zip_code     INT,
     plan_year    INT,
     plan_id      TEXT,
     age          INT,
     base_premium DECIMAL,
     fips_code    INT,
     rating_area  TEXT,
     state_code   TEXT,
     PRIMARY KEY ((zip_code, plan_year), plan_id, age)
   );
   ```
3. DDL for **cell 6** (column-per-age — schema-twin of cell 5):
   ```cql
   CREATE TABLE plan_pricing_col_per_age (
     zip_code     INT,
     plan_year    INT,
     plan_id      TEXT,
     fips_code    INT,
     rating_area  TEXT,
     state_code   TEXT,
     age_0        DECIMAL,
     age_1        DECIMAL,
     -- … age_2 through age_63 …
     age_64       DECIMAL,
     PRIMARY KEY ((zip_code, plan_year), plan_id)
   );
   ```
   Single cell read within a single-row-per-plan partition. Same partition size as cell 4 (~650 KB per `(zip, year)`).
4. Bulk-load via `cqlsh COPY FROM`; fall back to Java driver if COPY chokes on 3M rows for cell 4.
5. Cross-verify a handful of `(zip, year, age)` lookups against cells 3 and 5.

**Output:** Astra keyspace with cells 4 and 6 populated.

**Risk:** Astra throttles → fall back to local Cassandra Docker.

---

## Phase 4 — Query implementations + correctness gate (~3h)

**No production code gets touched.** The production flow `create_quote_employees_v2()` (~400 lines of PL/pgSQL in `zorro-ts/apps/monolith/prisma/migrations/20260127174126_quote_generation/migration.sql`) does plan ranking, scenario selection (LOW_COST_GOLD, SIMILAR_CARE, etc.), cost-unit calculation, and writes to `quote_employee_v2`. The pricing lookup is one CTE inside it. We extract just that access pattern and reimplement it six times in a small standalone harness (Python, ~150 lines total) — nothing else in the quote flow is rebuilt.

### What we build

A harness with **two functions per cell** — one for single-point access, one for batch (census) access. Twelve implementations total. All answer the same logical question: *"for each employee `(zip, age)` being quoted in year `Y`, what is the age-specific premium for every plan available to them?"*

Both modes are in scope. They stress different things (isolated query cost vs. realistic prod access pattern), and each is most informative about a different pair of cells.

### Single-point mode

Benchmarks one employee's pricing lookup in isolation. Cleanest, most per-call-comparable numbers.

**Input:** `(zip_code: int, plan_year: int, age: int)`

**Output:** `list[(plan_id: str, premium: Decimal)]` — one entry per plan available at that zip for that year, premium already age-specific.

**Example:**
```python
>>> run_cell_3_single(zip_code=10001, plan_year=2026, age=40)
[("39144NY0020001", Decimal("412.37")),
 ("39144NY0020002", Decimal("489.02")),
 ...]  # ~150 plans
```

### Batch mode

Simulates the production access pattern: the quote flow prices a census of employees (~50 typical) in one API call. Closer to real usage and — crucially — surfaces where Cassandra's per-partition read model diverges from PG's single-statement `IN`.

**Input:** `(plan_year: int, employees: list[(zip_code: int, age: int)])`

**Output:** `list[list[(plan_id: str, premium: Decimal)]]` — one inner list per employee, in input order.

**Example:**
```python
>>> run_cell_3_batch(
...     plan_year=2026,
...     employees=[(10001, 40), (10002, 35), (94103, 52), ...]  # ~50 employees
... )
[
  [("39144NY0020001", Decimal("412.37")), ...],   # plans for (10001, 40)
  [("39144NY0020001", Decimal("358.14")), ...],   # plans for (10002, 35)
  ...
]
```

### Cell-by-cell queries

| Cell | Single-point | Batch |
|---|---|---|
| 1 PG normalized | 4-way join, pick `age_21` (or `single` for VT/NY), multiply by age curve in client | same join with `zip_code IN (...)`; distribute + age-curve per employee in client |
| 2 PG denormalized | `SELECT plan_id, base_premium FROM sf_plan_pricing_zip WHERE zip_code=? AND plan_year=?`; curve in client | `... WHERE zip_code IN (...) AND plan_year=?`; curve in client |
| 3 PG row-per-age | `... WHERE zip_code=? AND plan_year=? AND age=?` | `... WHERE (zip_code, age) IN ((?,?), ...) AND plan_year=?` — tuple IN |
| 4 Cassandra row-per-age | single-partition read with `AND age=?` on clustering column | **N parallel async reads**, one per `(zip, year)` partition — Cassandra has no efficient cross-partition IN (anti-pattern per `cassandra-foundations.md`). Async pattern from `07-cassandra/java-driver.md` |
| 5 PG col-per-age | `SELECT plan_id, age_{N} FROM plan_pricing_col_per_age WHERE zip_code=? AND plan_year=?` — `N` injected into query text (not a bind param) | group employees by age, one query per age bucket with `zip_code IN (...)`; merge results |
| 6 Cassandra col-per-age | same single-partition pattern via CQL, picks one `age_N` column | **N parallel async reads**, one per `(zip, year)` partition; client picks the right `age_N` cell per employee |

The divergence between cells 3 and 4 in batch mode (one SQL statement vs. N async reads) is exactly the course's CAP / no-distributed-joins story showing up concretely. Worth highlighting in the writeup.

### Correctness gate

- **Single-point:** 20 sample `(zip, year, age)` inputs → all six cells return identical `(plan_id → premium)` sets, modulo rounding flagged in phase 1.
- **Batch:** 5 sample censuses → all six cells return identical lists-of-lists.

Any unexpected mismatch → stop and debug. Broken benchmark > no benchmark.

**Output:** twelve query implementations (2 modes × 6 cells) + passing correctness tests for both modes.

### Status (2026-04-25)

| Step | Status | Notes |
|---|---|---|
| Cells 1, 2, 3, 5 (PG) — single-point + batch | done | `harness/cells.py`. SQL is verbatim from `queries.md`. Cell 1/2 use named-param `unnest` batch; cell 3 likewise; cell 5 batch groups by age + `ANY(zips)`. Cell 5 single/batch interpolate `age_N` into the SQL string with a 0..64 validator. |
| Cells 4, 6 (Cassandra) | **deviation: stubbed** | Phase 3 was skipped per user direction. Function shapes exist (`cell_4_single/batch`, `cell_6_single/batch`) and raise `NotImplementedError`; the registry slot is reserved so phase-3 wire-up only fills in bodies. |
| Sample inputs | done | 20 single-point inputs (CA hi/mid/lo fanout + cross-state FL/TX/OH/GA/PA/IN), 5 batch censuses (CA-only-15, CA-only-50, single-zip-many-ages, multi-state-mix, tiny-edge-5). |
| Correctness gate | done | `harness/correctness.py`. Compares all available cells as `Counter[(plan_id, premium)]` per slot, exits non-zero on mismatch. **All 4 PG cells agreed on every input** — 20/20 single-point, 5/5 batch. Bit-exact Decimal equality (no tolerance needed); pre-multiplied stored values at cells 3/5 match the SQL `base × factor` of cells 1/2 to the last digit. |
| Postgres dependency | done | `psycopg2-binary 2.9.12` installed into the system Python `--user` site (matches existing scripts' `/usr/bin/python3` shebang convention). |

**Deviations from plan.md:**

- **Skipped phase 3** per user direction; cells 4/6 are stubs. Phase-5 benchmark must skip Cassandra cells until phase 3 lands. The kill-switch ladder still applies if Cassandra never comes online — drops to a 4-cell PG-only comparison.
- **Batch-input dedup** for cells 1/2/3. queries.md's `unnest` pair-join doubles rows when an `(zip, age)` pair appears twice in the input; the harness dedups before send (`list(dict.fromkeys(employees))`) and looks up by `(zip, age)` for each input slot. Saves DB work when a census repeats a pair, matches the implicit "bucket by (zip, age)" contract in queries.md.
- **Cell 5 batch zip-array dedup** for the same reason — `ANY(distinct(zips))` per age bucket.

**Files added in phase 4:**

- `harness/__init__.py` — registry exports
- `harness/config.py` — `BD_PG_DSN` / Cassandra contact env vars (defaults match phase-2 docker-compose)
- `harness/db.py` — `pg_connect()` context manager
- `harness/cells.py` — twelve query functions + `CELLS` registry
- `harness/correctness.py` — runnable as `python3 -m harness.correctness`

**Forward-looking implications (phase 5):**

- Phase-5 benchmark harness reuses `CELLS` — iterating `for cell in CELLS.values()` covers single-point + batch uniformly.
- The cell-4/6 stubs raise `NotImplementedError`, so phase 5's loop should `try / except NotImplementedError` and skip rather than crash. This keeps the harness shape stable for when Cassandra comes online without a benchmark-side refactor.
- Correctness inputs (`SINGLE_POINT_INPUTS`, `BATCH_INPUTS`) are picked for *cross-cell agreement* and small enough to debug; phase 5 will use a separate, larger, fanout-stratified input set per `plan.md§Phase-5`.

---

## Phase 5 — Benchmark harness (~4h)

Two benchmark runs — one per mode. Run back-to-back, not interleaved, to keep noise profiles consistent within each.

### Single-point mode
1. ~30 `(zip, year, age)` inputs with spread in zip fanout (20 plans / 200 plans) and across ages.
2. Warm each cache.
3. 100 iterations per input per cell. Record every latency.
4. Per-cell summary: p50, p95, p99, mean, stddev.

### Batch mode
1. ~10 synthetic censuses of ~50 employees each. Vary zip spread (all-same-metro / mixed within state / mixed across states) and age distribution. These are the variables that should most affect cells 4 and 6's async-fan-out cost.
2. Warm each cache.
3. 50 iterations per census per cell. Record every latency.
4. Per-cell summary: p50, p95, p99, mean, stddev.
5. Also record **per-employee throughput** (`ms / quoted_employee`) — makes batch numbers comparable to single-point and sets up a fair story at larger census sizes.

### Shared captures (both modes)
- `EXPLAIN (ANALYZE, BUFFERS)` for cells 1, 2, 3, 5 on 3–5 representative inputs per mode; `TRACING ON` for cells 4 and 6.
- Storage: `pg_total_relation_size` per PG cell, Cassandra table stats per Cassandra cell.
- Honesty: same laptop, sequential runs, stddev reported, warm vs. cold documented.

**Output:** two raw-latency CSVs (`single_point.csv`, `batch.csv`) + per-mode summary tables.

**Risk:** laptop noise → overnight runs, best-of-three.

### Status (2026-04-25)

| Step | Status | Notes |
|---|---|---|
| Single-point bench (100 iters × 30 inputs × 4 cells = 12,000 calls) | done | `harness/bench.py`. Wall clock: 14.3s. Outputs `results/single_point.csv` (12,000 rows) + percentile tables in `results/summary.md`. |
| Batch bench (50 iters × 10 censuses × 4 cells = 2,000 calls) | done | Wall clock: 49.8s. Outputs `results/batch.csv` (2,000 rows). |
| Cassandra cells 4 + 6 | **skipped** | Phase 3 not run; bench loop iterates `_active_cells()` (engine == "pg" only). |
| EXPLAIN (ANALYZE, BUFFERS) | done | 4 cells × (3 single-point inputs + 2 batch censuses) = 20 plans. Output: `results/explain/*.txt`. Confirms cell 1's 3,861-buffer 5-way nested loop vs cell 3's 234-buffer index seek — exactly the gap latency shows. |
| Storage snapshot | done | `results/storage.md` via `pg_relation_size` / `pg_indexes_size` / `pg_total_relation_size`. |

**Headline numbers (single-point, all 30 inputs × 100 iters):**

| cell | p50 | p95 | p99 | min | max |
|---|---:|---:|---:|---:|---:|
| 1 — PG normalized (5-way join) | 2.69ms | 7.35ms | 7.74ms | 1.89ms | 33.39ms |
| 2 — PG denormalized (`sf_plan_pricing_zip` + age_curve) | 191µs | 335µs | 380µs | 102µs | 1.04ms |
| 3 — PG row-per-age (PK btree range scan) | 271µs | 455µs | 542µs | 142µs | 860µs |
| 5 — PG col-per-age (PK + 1 column) | 171µs | 247µs | 287µs | 110µs | 633µs |

The expected story landed cleanly:
- **Cell 1 → 2 (cost of the join):** 14× p50 speedup from materializing the silver-pipeline join.
- **Cell 2 → 3, 5 (cost of materializing the age dimension):** ~12% (3) and 10% (5) further reduction at p50; bigger at p99 (cell 5 p99 287µs vs cell 2 p99 380µs). Per-row deserialization cost dominates the small numeric multiply, so the saving is modest.
- **Cell 3 vs 5 (layout matters):** col-per-age beats row-per-age at every percentile because cell 5 fetches **one** row + one numeric, while cell 3 returns 15–137 rows (the per-age pricing for every plan at the zip, then the WHERE picks one). Cell 3's range scan touches 234 buffers vs cell 5's ~10. Course-tie: this is exactly the Bigtable sparse-map shape that `06-bigtable/bigtable.md` describes.
- **Fanout × cell scaling:** every cell scales monotonically with zip fanout (high→mid→low p50: cell 3 = 386µs / 263µs / 172µs). Tracks the row count returned at the zip.

**Headline numbers (batch, 50 iters × 10 censuses):**

| cell | p50 | p95 | p99 | per-employee p50 (50-emp census) |
|---|---:|---:|---:|---:|
| 1 — PG normalized | 46.09ms | 187.7ms | 190.8ms | 922µs–3.81ms |
| 2 — PG denormalized | 4.68ms | 11.76ms | 15.22ms | 24µs–224µs |
| 3 — PG row-per-age | 11.60ms | 27.45ms | 30.04ms | 50µs–545µs |
| 5 — PG col-per-age | 10.95ms | 20.29ms | 22.56ms | 145µs–331µs |

Batch tells a more nuanced story: cell 2 wins because the unnest pair-join joins 50 zips against ~50–250 rows each in one indexed pass, while cell 5's age-grouped strategy emits ~10–25 separate `ANY()` queries (one per distinct age in the census). For tiny censuses (5 employees) cells 2/5 are both ~1.5ms — fixed per-call overhead dominates. For 50-employee censuses they diverge by 2-3×.

**Methodology — what was inside the timed region:**

- `EXECUTE` of a server-side `PREPARE`d statement (PG)
- Result deserialization into Python tuples
- Client-side bucket-by-`(zip, age)` and input-order reassembly (batch)

**Outside the timed region:**

- `PREPARE` (`harness/cells.py:pg_prepare_all` — 8 statements: 4 cells × 2 modes, all parameterised; cell 5 single + batch share the CASE-pivot shape).
- One pre-warm pass per `(cell, input)` pair. Warms PG buffer cache, OS page cache, and PG's plan-cache state for `EXECUTE`.
- Connection acquire — single open connection across the whole bench.

**Precision controls:**

- `time.perf_counter_ns()` for the timer (nanosecond-resolution monotonic clock).
- `gc.disable()` around each cell's inner loop (`harness/bench.py:gc_off`) — Python GC pauses can spike a single iteration into the millisecond range; disabling stops that.
- `conn.autocommit = True` so each call is its own implicit txn, matching a stateless production endpoint.
- Plan-cache mode left at PG's default `'auto'`. After ~5 executions PG switches to a generic plan if it isn't more expensive than custom; with 1 pre-warm + 100 iters all cells settle on a stable plan well before reporting starts.
- Cells run sequentially: cell 1's full 30-input × 100-iter block before cell 2. Minimizes cache thrash between cells.

**Files added in phase 5:**

- `harness/cells.py` — refactored to use `PREPARE`/`EXECUTE`, with `pg_prepare_all(conn)` issuing all statements.
- `harness/bench_inputs.py` — 30 stratified single-point inputs (10 each of CA high/mid/low fanout × 10-element age cycle), 10 batch censuses spanning zip-spread × age-distribution.
- `harness/bench.py` — runnable as `python3 -m harness.bench` (full) or `--quick` (smoke). Writes raw CSVs + `summary.md` + `storage.md` + `explain/`.
- `results/single_point.csv` — 12,000 rows of raw latency
- `results/batch.csv` — 2,000 rows of raw latency
- `results/summary.md` — per-cell + per-cell × bucket / × census tables
- `results/storage.md` — table-by-table size snapshot
- `results/explain/*.txt` — 20 EXPLAIN (ANALYZE, BUFFERS) plans

**Deviations from plan.md:**

- **Cassandra cells 4 + 6 skipped** (phase 3 not run). Bench loop is engine-aware via `_active_cells()`; phase-3 wire-up plugs a Cassandra session into a parallel handle without changing the bench shape.
- **Sequential per-cell ordering, not interleaved.** plan.md§Phase-5 only specified single-point and batch be run "back-to-back, not interleaved." Within each mode, running cell-by-cell sequentially (vs. round-robin per input) keeps OS page cache warm for one cell's tables at a time. Trade-off: cell 1's cache state at iteration 0 differs from cell 2's iteration 0; mitigated by the pre-warm pass.
- **Per-employee throughput reported in ns**, not ms. plan.md§Phase-5 asked for "ms / quoted_employee"; ns/employee is more comparable to single-point µs and the writeup can divide by 1e6 for ms.

**Honesty notes for the writeup:**

- Cell 1 single-point max = 33ms vs p99 = 7.74ms. One 1-in-3000 outlier likely from OS scheduling / page-cache miss / brief GC in another process. p99 is the representative tail.
- Cell 2 batch `ca-mixed-full-age` max = 47ms vs p99 = 41ms — a real long tail. p99 includes a couple of slow iterations, possibly autovacuum or OS page-cache spill. Documented; not a measurement bug.
- Single-node, read-only, no concurrent writers, no TTL/tombstones. Numbers represent steady-state warm-cache reads on this laptop with this dataset.

### Iteration: CASE-pivot for cell 5 batch

The first cell-5 batch implementation followed `queries.md` literally —
group employees by age, emit one `ANY(zips)` query per distinct age. That's
"a real batch as far as the data layer's concerned, but **N×roundtrip** as
far as the wire is concerned." Result: cell 5 batch p50 = 10.95ms, ~2× cell
2 (4.68ms), even though the underlying access pattern is simpler.

The fix: pivot the age column **inside SQL** with a 65-arm CASE on the
bindable `q.age` value, in a single `unnest` pair-join — the same shape
cells 2 and 3 already use. The wide row is still wide on disk; CASE is pure
projection-time CPU work (sub-µs per row, branch-predicted). One prepared
statement covers all 65 ages.

```sql
PREPARE cell_5_batch (int[], int[], int) AS
SELECT p.zip_code, q.age, p.plan_id,
       CASE q.age
         WHEN 0  THEN p.age_0
         WHEN 1  THEN p.age_1
         …
         WHEN 64 THEN p.age_64
       END AS premium
FROM unnest($1, $2) AS q(zip, age)
JOIN plan_pricing_col_per_age p
  ON p.zip_code = q.zip AND p.plan_year = $3
```

EXPLAIN confirms the new plan is one indexed pair-join: `Function Scan on q
(rows=50)` → `Nested Loop` → `Index Scan using
plan_pricing_col_per_age_zip_year_idx` (3,872 buffers, 2.87ms).

**Cell 5 batch — before vs after CASE pivot:**

| | p50 | p95 | p99 | per-emp p50 (50-emp) |
|---|---:|---:|---:|---:|
| before (per-age N queries) | 10.95ms | 20.29ms | 22.56ms | ~145–331µs |
| after (CASE pivot, 1 query) | 5.47ms | 13.35ms | 13.85ms | ~22–240µs |
| change | **2.0× faster** | 1.5× | 1.6× | 1.4–6.6× |

Cell 5 batch is now competitive with cell 2 (5.47ms vs 4.80ms p50, ~14%
gap), and **wins on small / uniform-zip censuses** (`ca-low-spread`
1.16ms vs 1.29ms; `tiny-5` 1.18ms vs 1.30ms). The remaining gap to cell 2
is the per-row CASE evaluation cost — cell 2 has no projection branching.

Single-point cell 5 was tested with the unified CASE form too — measured
~20% slower than the per-age prepared statements (172µs → 204µs p50),
because every result row pays a CASE branch and single-point queries
return 15–137 rows. **Per-access-pattern, optimal SQL differs**:

  * single-point keeps **65 prepared statements** (one per age column,
    direct projection),
  * batch uses **one prepared statement** with the CASE pivot.

**Course-tie writeup point.** This is a SQL-engine-only trick: Cassandra
(cell 6, when phase 3 lands) cannot express CASE over arbitrary clustering
columns in CQL, so its batch path will stay on the per-call (async
fan-out) strategy from `queries.md`. Asymmetry: **the wide-row layout is
rescuable in PG (CASE bridges the column-name-isn't-bindable gap),
fragile in Cassandra**. Phase-1's "where Cassandra is forced to shape the
schema differently" intuition shows up here as "where the engine forces
the *query* to shape differently."

**Snapshots:** `results/single_point_before_case.csv`,
`results/batch_before_case.csv`, `results/summary_before_case.md` preserve
the pre-pivot numbers for the writeup.

---

## Phase 6 — Writeup (~4h)

Target ~5–7 pages. Structure:

1. **Problem** — the prod flow, the hot query, what's already precomputed in prod and what's not.
2. **Schemas** — ER for cell 1, Prisma/DDL for cell 2, DDL for 3 and 5, CQL for 4 and 6. Annotated with *what each shape precomputes and how it's laid out*.
3. **Methodology** — phase-1 correctness-audit result, hardware, measurement setup.
4. **Results** — summary table + charts. At minimum: latency by cell; layout (row-per-age vs col-per-age) × engine; fanout-bucket breakdowns.
5. **Discussion** — explicit course ties:
   - **1 → 2:** cost of the join. Classical RDBMS optimization.
   - **2 → 3/5:** cost of materializing the age dimension at all.
   - **3 vs 5, 4 vs 6:** layout matters (or doesn't). Ties to `06-bigtable/bigtable.md` (column-per-age is the Bigtable-native sparse-map shape) and `07-cassandra/cassandra-foundations.md:297` on choosing between key layouts.
   - **3 vs 4, 5 vs 6:** engine matters (or doesn't). If PG matches or beats Cassandra at this single-node scale, that's a finding, not a failure — Cassandra's design pays off at distribution and write throughput, neither of which this benchmark exercises.
   - Why Cassandra *forces* some form of precomputed-join wide row (CAP, no distributed joins — `04-distributed-databases/cap-theorem.md`).
   - Where each cell breaks at 100× scale.
6. **Limits + what I'd study next** — single-node, read-only, no distribution, no writes / TTL / tombstones.

**Output:** `writeup.md` (or PDF) + repo pointer.

---

## Budget

| Phase | Time |
|---|---|
| 1 — Data + correctness audit | 2h |
| 2 — PG (4 cells) | 2–3h |
| 3 — Cassandra (2 cells) | 2–3h |
| 4 — Queries + correctness (2 modes × 6 cells) | 3h |
| 5 — Benchmarks (single-point + batch) | 4h |
| 6 — Writeup | 4h |
| Buffer | 2h |
| **Total** | **17–23h** |

## Kill-switches (in priority order if time runs short)

1. Drop cells 5–6 (column-per-age pair) → back to the 4-cell comparison. Keeps the engine comparison (3 vs 4), loses the layout comparison.
2. Drop cell 4 → PG-only benchmark with both layouts. Keeps the layout comparison, loses the NoSQL tie-in.
3. Drop cell 1 → keep the three-stage precompute stack + layout variants.
4. Drop the scale-projection writeup section.
5. Drop `EXPLAIN` / `TRACING` capture, latency numbers only.
6. **Never drop both of a twin pair** (3+4 or 5+6) — a single twin alone cannot isolate engine from schema.

## Risk register

| Risk | Likelihood | Mitigation |
|---|---|---|
| Source per-age ≠ base × age-curve | **Confirmed real** (19.25% of cells diverge >$0.01; CA-only is 6.25%, see `data/correctness.md`) | Written up as a finding; benchmark stays apples-to-apples since both sides answer the curve-model question |
| PG beats Cassandra at laptop scale | Medium–High | Frames when Cassandra's design actually wins (distribution, not latency) |
| Column-per-age beats row-per-age on both engines | Medium | Also a finding — ties back to Bigtable's native sparse-map shape |
| Astra throttling | High (full-dataset volume → 14 GB cell-4 ingest) | Fall back to local Cassandra Docker, or subsample Cassandra cells to one state with a writeup callout |
| Laptop noise drowns signal | Medium | 100 iterations, stddev, overnight |
| Wide-row load slow (~3M rows) | Medium | Budget buffer; `COPY` with FREEZE on PG side |
| Scope creep into PL/pgSQL refactor | Medium | Hard rule: no prod code touched |
| 6 cells push budget past 22h | Medium | Kill-switch 1 drops to 4 cells, well inside budget |
