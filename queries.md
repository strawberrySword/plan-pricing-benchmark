# Benchmark Queries

Concrete SQL / CQL for every cell in both single-point and batch modes. Twelve queries total. The data shapes are pinned down first so the queries can be read without cross-referencing.

Named parameters (`:zip`, `:year`, `:age`, `:zip_array`, `:age_array`) are illustrative — actual bind syntax depends on the driver.

---

## Data

### Data-scope decisions (to simplify the benchmark)

- **One non-community-rated state** (e.g. California). Avoids the VT/NY `single`-column branch in `cdc_pricings` — for community-rated states all ages share one premium (`single`), so the per-age shape becomes trivially uniform and uninteresting for cells 3–6. Picking CA keeps the per-age dimension meaningful.
- **Non-tobacco premiums only.** `cdc_pricings` also stores tobacco variants (`age_0_tobacco` etc.); we drop them. Adding them back would be another wide dimension, not where the course value lies.
- **Active + marketed plans only.** Matches the PySpark pipeline filter (`is_active = true`, `actively_marketed = true`, `length(plan_id) = 14`).
- **`age_curve` carries all states even though we benchmark CA.** Schema is state-keyed regardless of which state we query — matches the real-system shape and keeps the `ac.state = pl.state` / `ac.state = p.state_code` join clause honest.

### Input data — normalized CDC source (cell 1)

Four tables imported directly from `data-warehouse/src/tornado/seed/data/` CSVs.

**`cdc_plans`** — one row per plan per year:

| column | type | notes |
|---|---|---|
| `id` | TEXT (14-char) | plan identifier |
| `state` | TEXT(2) | state code |
| `year` | INT | plan year |
| `service_area_id` | TEXT | FK into service-area mapping |
| `actively_marketed` | BOOLEAN | filter: must be true |
| `is_active` | BOOLEAN | filter: must be true |

**`cdc_pricings`** — one row per `(plan, rating_area)`:

| column | type | notes |
|---|---|---|
| `plan_id` | TEXT | FK → `cdc_plans.id` |
| `year` | INT | |
| `rating_area_id` | TEXT | e.g. `"CA01"` (unformatted) |
| `single` | NUMERIC | community-rated states only (VT, NY) — unused in our scope |
| `age_0` … `age_64` | NUMERIC | **per-age non-tobacco premium — 65 columns** |

**`cdc_zip_counties`** — rating-area ↔ geo mapping:

| column | type |
|---|---|
| `rating_area_id` | TEXT |
| `year` | INT |
| `county_id` | INT (FIPS) |
| `zip_code_id` | INT |

**`cdc_service_area_zip_counties`** — which zips each plan's service area actually serves:

| column | type |
|---|---|
| `service_area_id` | TEXT |
| `county_id` | INT |
| `zip_code_id` | INT |
| `year` | INT |

Indexes (PG, cell 1 only): PKs on each source; composite indexes `(plan_id, year)` on `cdc_pricings`, `(rating_area_id, year)` on `cdc_zip_counties`, `(service_area_id, year)` and `(zip_code_id, year)` on `cdc_service_area_zip_counties` to support the join path.

### Age curve (cells 1 and 2) — Postgres reference table, state-keyed

The age curve is **state-specific** — each state has its own factor schedule. A single reference table keyed by `(state, age)`:

```sql
CREATE TABLE age_curve (
  state  TEXT    NOT NULL,
  age    INT     NOT NULL,
  factor NUMERIC NOT NULL,
  PRIMARY KEY (state, age)
);
```

Row count: ~50 states × 65 ages ≈ 3,250 rows total. Tiny. PK supports the `(state, age)` point lookup.

**The multiplication happens in SQL, inside the benchmark query — not in client code.** This is deliberate: moving the age-curve calculation from client to DB is exactly the runtime cost the project is challenging. Cells 3–6 materialize that computation away at load time; for the cells 1–2 baseline to reflect what the production pattern actually costs, the computation must sit in the read path the DB serves. Cells 1 and 2 `JOIN age_curve` and return `base_premium * factor` as the final age-specific premium.

Shape of a row: `("CA", 40, 1.278)`. Cell 1 joins on `(plans.state, :age)`. Cell 2 joins on `(sf_plan_pricing_zip.state_code, :age)`. In batch mode the `:age` bind becomes `q.age` from the unnested input pairs.

Cells 3–6 have age-adjusted premiums materialized at write time; they do not touch `age_curve` at query time and don't need it in their stores. (Cassandra has no copy of `age_curve` — cells 4 and 6 read pre-computed per-age values.)

### Derived forms (cells 2–6)

DDL is in `plan.md`. Semantic summary:

| Cell | Table | `base_premium` stored is… | 1 row per |
|---|---|---|---|
| 2 | `sf_plan_pricing_zip` (PG) | `age_21` value only | `(plan, zip, fips, year)` |
| 3 | `plan_pricing_row_per_age` (PG) | `age_N` value for row's age | `(plan, zip, fips, year, age)` |
| 4 | `plan_pricing_row_per_age` (Cassandra) | same as cell 3 | same as cell 3 |
| 5 | `plan_pricing_col_per_age` (PG), 65 `age_N` columns | each column = `cdc_pricings.age_N` | `(plan, zip, fips, year)` |
| 6 | `plan_pricing_col_per_age` (Cassandra), 65 `age_N` columns | same as cell 5 | same as cell 5 |

Cells 3 and 4 are schema-twins (same columns, same key ordering) on the row-per-age layout. Cells 5 and 6 are schema-twins on the column-per-age layout.

**Derivation of cells 3–6 at load time:** each stored premium is computed as `source.age_21 * age_curve[plan.state, age]` — the *result* of the cells-1-and-2 SQL computation, pre-materialized. This keeps all six cells semantically equivalent (same answer for any `(zip, year, age)`) so the benchmark measures read-time cost only, not data-semantics differences. The phase-1 correctness audit records whether this derivation agrees with the source's raw per-age columns (`cdc_pricings.age_N`) — a side-finding about production data, not a choice-point for cell construction.

---

## Queries

Every cell has a single-point function and a batch function. The single-point contract is `(zip, year, age) → [(plan_id, premium)]`. The batch contract is `(year, [(zip, age), …]) → [[(plan_id, premium), …], …]` (outer order = input order).

### Cell 1 — Normalized Postgres

The 4-way join the PySpark pipeline does, plus a 5th join to `age_curve` for the state-specific age factor. `age_21 × factor` is computed in SQL. Nothing is deferred to client code except result deserialization.

**Single-point:**
```sql
SELECT
  pl.id AS plan_id,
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
  ON ac.state = pl.state AND ac.age = :age
WHERE pl.year = :year
  AND zc.zip_code_id = :zip
  AND pl.is_active = true
  AND pl.actively_marketed = true
  AND length(pl.id) = 14;
```

Client: emit rows as-is.

**Batch:**

Drive from `unnest` so each input pair carries its own `age` into the join against `age_curve`:

```sql
SELECT
  q.zip AS zip_code,
  q.age AS employee_age,
  pl.id AS plan_id,
  pr.age_21 * ac.factor AS premium
FROM unnest(:zip_array::int[], :age_array::int[]) AS q(zip, age)
JOIN cdc_zip_counties zc
  ON zc.zip_code_id = q.zip AND zc.year = :year
JOIN cdc_service_area_zip_counties sa
  ON sa.zip_code_id = q.zip
 AND sa.county_id = zc.county_id
 AND sa.year = :year
JOIN cdc_plans pl
  ON pl.service_area_id = sa.service_area_id
 AND pl.year = :year
 AND pl.is_active = true
 AND pl.actively_marketed = true
 AND length(pl.id) = 14
JOIN cdc_pricings pr
  ON pr.plan_id = pl.id
 AND pr.year = :year
 AND pr.rating_area_id = zc.rating_area_id
JOIN age_curve ac
  ON ac.state = pl.state AND ac.age = q.age;
```

Client: bucket rows by `(zip_code, employee_age)` and reassemble by input order.

---

### Cell 2 — Denormalized Postgres (`sf_plan_pricing_zip`)

Production-shaped single-table scan on the indexed `(zip_code, plan_year)`, joined with `age_curve` on `(state_code, :age)` to apply the state-specific factor in SQL.

**Single-point:**
```sql
SELECT
  p.plan_id,
  p.base_premium * ac.factor AS premium
FROM sf_plan_pricing_zip p
JOIN age_curve ac
  ON ac.state = p.state_code AND ac.age = :age
WHERE p.zip_code = :zip
  AND p.plan_year = :year;
```

Client: emit rows as-is.

**Batch:**
```sql
SELECT
  p.zip_code,
  q.age AS employee_age,
  p.plan_id,
  p.base_premium * ac.factor AS premium
FROM unnest(:zip_array::int[], :age_array::int[]) AS q(zip, age)
JOIN sf_plan_pricing_zip p
  ON p.zip_code = q.zip
 AND p.plan_year = :year
JOIN age_curve ac
  ON ac.state = p.state_code
 AND ac.age = q.age;
```

Client: bucket by `(zip_code, employee_age)` to preserve input order.

---

### Cell 3 — Postgres row-per-age

Age materialized as a row dimension. PK `(zip_code, plan_year, plan_id, age)` supports the query as a btree index seek. No client-side multiplication.

**Single-point:**
```sql
SELECT plan_id, base_premium
FROM plan_pricing_row_per_age
WHERE zip_code = :zip
  AND plan_year = :year
  AND age = :age;
```

Client: emit rows as-is.

**Batch:** `unnest` pair-join — clean parameter binding, one statement.
```sql
SELECT p.zip_code, p.age, p.plan_id, p.base_premium
FROM unnest(:zip_array::int[], :age_array::int[]) AS q(zip, age)
JOIN plan_pricing_row_per_age p
  ON p.zip_code = q.zip AND p.age = q.age
WHERE p.plan_year = :year;
```

Client: bucket by `(zip_code, age)`, join back to input list preserving order.

---

### Cell 4 — Cassandra row-per-age (schema-twin of cell 3)

Partition `((zip_code, plan_year))`, clustering `(plan_id, age)`. Single-partition single-slice read.

**Single-point:**
```cql
SELECT plan_id, base_premium
FROM plan_pricing_row_per_age
WHERE zip_code = :zip
  AND plan_year = :year
  AND age = :age;
```

Client: emit rows as-is.

**Batch:** N parallel async reads, one per employee. Cassandra has no efficient cross-partition `IN` — using `IN` on a composite partition key is an anti-pattern (coordinator fans out serially on its thread). The idiomatic fix is driver-level async fan-out (pattern documented in `07-cassandra/java-driver.md`).

```python
stmt = session.prepare("""
    SELECT plan_id, base_premium
    FROM plan_pricing_row_per_age
    WHERE zip_code = ? AND plan_year = ? AND age = ?
""")

futures = [
    session.execute_async(stmt, (zip, year, age))
    for (zip, age) in employees
]
return [
    [(r.plan_id, r.base_premium) for r in fut.result()]
    for fut in futures
]
```

---

### Cell 5 — Postgres column-per-age

65 age columns per row. The query needs to project *one* of those columns, chosen by the `age` parameter — but `age_N` is a column name, not a bind param (SQL column names are parsed, not bound). Two ways to pivot:

1. **Interpolate the column name into the SQL string** (`age_{age}`). Optimal projection — exactly one column read off the wide row, no per-row branching. But the SQL text varies per call, so each distinct age is its own prepared statement.
2. **Project all 65 columns and pick one with a 65-arm `CASE`** on a bindable age value. One prepared statement covers every age, at the cost of a per-row branch (sub-µs, branch-predicted).

We use **(2) for both single-point and batch** — one query shape, one EXPLAIN plan, one comparison point against cell 6 (Cassandra). The CASE evaluates per matched row at projection time; the underlying I/O is unchanged because PG reads all 65 columns off the same row regardless.

**Single-point:**
```sql
SELECT plan_id,
       CASE :age
         WHEN 0  THEN age_0
         WHEN 1  THEN age_1
         …
         WHEN 64 THEN age_64
       END AS premium
FROM plan_pricing_col_per_age
WHERE zip_code = :zip AND plan_year = :year;
```

Client: emit rows as-is.

**Batch:** one `unnest` pair-join — same shape as cell 2 / cell 3 batch. The CASE pivots on `q.age` from the unnested input pairs, so each result row picks the right `age_N` column for its employee.

```sql
SELECT p.zip_code,
       q.age AS employee_age,
       p.plan_id,
       CASE q.age
         WHEN 0  THEN p.age_0
         WHEN 1  THEN p.age_1
         …
         WHEN 64 THEN p.age_64
       END AS premium
FROM unnest(:zip_array::int[], :age_array::int[]) AS q(zip, age)
JOIN plan_pricing_col_per_age p
  ON p.zip_code = q.zip AND p.plan_year = :year;
```

Client: bucket by `(zip_code, employee_age)` to preserve input order.

---

### Cell 6 — Cassandra column-per-age (schema-twin of cell 5)

Partition `((zip_code, plan_year))`, clustering `(plan_id)`. Query picks one of 65 `age_N` cells per row — like cell 5, the column name is interpolated into the CQL string at client time.

**Single-point:**
```python
cql = f"""
    SELECT plan_id, age_{age} AS premium
    FROM plan_pricing_col_per_age
    WHERE zip_code = ? AND plan_year = ?
"""
rows = session.execute(session.prepare(cql), (zip, year))
return [(r.plan_id, r.premium) for r in rows]
```

**Batch:** async fan-out, one read per employee. Prepared statements are cached per distinct age so we don't re-prepare inside the hot loop.

```python
distinct_ages = {a for (_, a) in employees}
stmts_by_age = {
    age: session.prepare(f"""
        SELECT plan_id, age_{age} AS premium
        FROM plan_pricing_col_per_age
        WHERE zip_code = ? AND plan_year = ?
    """)
    for age in distinct_ages
}

futures = [
    session.execute_async(stmts_by_age[age], (zip, year))
    for (zip, age) in employees
]
return [
    [(r.plan_id, r.premium) for r in fut.result()]
    for fut in futures
]
```

---

## Timing boundary (what each call includes)

Inside the timed region for every cell:

- Connection acquire from pool (pool pre-warmed, so typically near-zero).
- Statement execute (including any prepare-cache lookup for Cassandra).
- Full result deserialization into Python objects.
- Client-side post-processing: zip / `(zip, age)` bucketing and input-order reassembly (all batch queries), async await (cells 4, 6 batch).

Age-curve multiplication happens **in SQL** for cells 1 and 2 (JOIN to `age_curve`), so that work is inside the DB-side portion of the timed region. There is no client-side age-curve multiplication in any cell — the cells 1–2 vs cells 3–6 comparison is purely about *where and when* the computation happens in the read path, not about moving it from the DB to the client.

Outside the timed region:

- Statement preparation (done once, pre-warm).
- Warm-up iteration (run once per input, discard).
- Data load, cache seeding.

This keeps the benchmark honest about what a quote-generation code path actually pays per call, without letting one-time setup costs contaminate the comparison.

## Query-plan captures

After timing, for diagnostic context:

- **PG (cells 1, 2, 3, 5):** `EXPLAIN (ANALYZE, BUFFERS)` on 3–5 representative inputs per mode.
- **Cassandra (cells 4, 6):** `TRACING ON` for the same inputs, showing partition read path, SSTables touched, row cache vs. key cache hits.

Written to `results/explain/` alongside the latency CSVs.
