-- Phase 2 — Postgres schemas for shared age_curve + cells 1, 2, 3.
-- Cell 5 (col_per_age, 65 age_N columns) lives in 01b_col_per_age.sql, generated
-- programmatically. Indexes are deferred to 03_indexes.sql so COPY runs without
-- index-maintenance overhead.

SET client_min_messages = WARNING;

DROP TABLE IF EXISTS plan_pricing_row_per_age CASCADE;
DROP TABLE IF EXISTS sf_plan_pricing_zip      CASCADE;
DROP TABLE IF EXISTS cdc_service_area_zip_counties CASCADE;
DROP TABLE IF EXISTS cdc_zip_counties         CASCADE;
DROP TABLE IF EXISTS cdc_pricings             CASCADE;
DROP TABLE IF EXISTS cdc_plans                CASCADE;
DROP TABLE IF EXISTS age_curve                CASCADE;

-- Shared reference table — keyed by (state, age). Joined inside cells 1 and 2.
CREATE TABLE age_curve (
  state  TEXT    NOT NULL,
  age    INT     NOT NULL,
  factor NUMERIC NOT NULL,
  PRIMARY KEY (state, age)
);

-- ---------- Cell 1 — Normalized CDC ----------
-- Schemas pre-filtered at load time:
--   * YEAR = 2026, IS_ACTIVE = true on every CDC table
--   * tobacco/age_65/single columns dropped from cdc_pricings (project scope)
-- Filters retained as columns/values inside queries to mirror the production
-- query path; on this filtered dataset they all match.

CREATE TABLE cdc_plans (
  id                TEXT    NOT NULL,
  state             TEXT    NOT NULL,
  year              INT     NOT NULL,
  service_area_id   TEXT    NOT NULL,
  actively_marketed BOOLEAN NOT NULL,
  is_active         BOOLEAN NOT NULL,
  PRIMARY KEY (id, year)
);

CREATE TABLE cdc_pricings (
  plan_id        TEXT NOT NULL,
  year           INT  NOT NULL,
  rating_area_id TEXT NOT NULL,
  age_0  NUMERIC, age_1  NUMERIC, age_2  NUMERIC, age_3  NUMERIC, age_4  NUMERIC,
  age_5  NUMERIC, age_6  NUMERIC, age_7  NUMERIC, age_8  NUMERIC, age_9  NUMERIC,
  age_10 NUMERIC, age_11 NUMERIC, age_12 NUMERIC, age_13 NUMERIC, age_14 NUMERIC,
  age_15 NUMERIC, age_16 NUMERIC, age_17 NUMERIC, age_18 NUMERIC, age_19 NUMERIC,
  age_20 NUMERIC, age_21 NUMERIC, age_22 NUMERIC, age_23 NUMERIC, age_24 NUMERIC,
  age_25 NUMERIC, age_26 NUMERIC, age_27 NUMERIC, age_28 NUMERIC, age_29 NUMERIC,
  age_30 NUMERIC, age_31 NUMERIC, age_32 NUMERIC, age_33 NUMERIC, age_34 NUMERIC,
  age_35 NUMERIC, age_36 NUMERIC, age_37 NUMERIC, age_38 NUMERIC, age_39 NUMERIC,
  age_40 NUMERIC, age_41 NUMERIC, age_42 NUMERIC, age_43 NUMERIC, age_44 NUMERIC,
  age_45 NUMERIC, age_46 NUMERIC, age_47 NUMERIC, age_48 NUMERIC, age_49 NUMERIC,
  age_50 NUMERIC, age_51 NUMERIC, age_52 NUMERIC, age_53 NUMERIC, age_54 NUMERIC,
  age_55 NUMERIC, age_56 NUMERIC, age_57 NUMERIC, age_58 NUMERIC, age_59 NUMERIC,
  age_60 NUMERIC, age_61 NUMERIC, age_62 NUMERIC, age_63 NUMERIC, age_64 NUMERIC,
  PRIMARY KEY (plan_id, year, rating_area_id)
);

CREATE TABLE cdc_zip_counties (
  rating_area_id TEXT NOT NULL,
  year           INT  NOT NULL,
  county_id      INT  NOT NULL,
  zip_code_id    INT  NOT NULL,
  PRIMARY KEY (rating_area_id, year, county_id, zip_code_id)
);

CREATE TABLE cdc_service_area_zip_counties (
  service_area_id TEXT NOT NULL,
  county_id       INT  NOT NULL,
  zip_code_id     INT  NOT NULL,
  year            INT  NOT NULL,
  PRIMARY KEY (service_area_id, county_id, zip_code_id, year)
);

-- ---------- Cell 2 — Denormalized (production-shaped sf_plan_pricing_zip) ----------
-- Mirrors the prod prisma schema (external.prisma:45) minus
-- county_name/state_price_factor/base_premium_stand which the silver pipeline
-- does not populate. PK and indexes match prod; phase-1 derivation is verbatim
-- the silver join chain.

CREATE TABLE sf_plan_pricing_zip (
  state_code   TEXT    NOT NULL,
  fips_code    INT     NOT NULL,
  zip_code     INT     NOT NULL,
  plan_id      TEXT    NOT NULL,
  rating_area  TEXT,
  base_premium NUMERIC NOT NULL,
  plan_year    INT     NOT NULL,
  PRIMARY KEY (plan_id, zip_code, fips_code, plan_year)
);

-- ---------- Cell 3 — Row-per-age ----------
-- Age materialized as an extra key dimension. PK is a *covering* btree:
-- key columns (zip_code, plan_year, age, plan_id, fips_code) plus
-- INCLUDE(base_premium) so the cell-3 single-point query is satisfied by
-- an Index Only Scan (no heap fetch).
--
-- PK key column order is (zip_code, plan_year, age, plan_id, fips_code) —
-- the cell-3 query filters (zip_code, plan_year, age) so those three are
-- the leading prefix. plan_id + fips_code follow only to preserve
-- per-(plan, fips) uniqueness (multi-county zips have one row per fips,
-- mirroring cell 2's natural cardinality).
--
-- The PK is built as a UNIQUE INDEX with INCLUDE first, then promoted to
-- PRIMARY KEY USING INDEX. PostgreSQL doesn't allow `INCLUDE` on a PK
-- declared inline in CREATE TABLE; the unique-index-then-promote pattern
-- gives us the same constraint guarantee with a covering payload.
--
-- Phase-5 evolution (see results/summary.md§Findings for full numbers):
--   * v1: PK (zip_code, plan_year, plan_id, fips_code, age) — `age` last,
--     sliced-then-filtered scan, ~1.5× the buffer hits of cell 2 despite
--     returning the same N rows.
--   * v2: PK reordered to (zip_code, plan_year, age, plan_id, fips_code) —
--     leading-prefix seek, single-point latency -35%, batch -57%, index
--     storage -40% (leaf-level dedup of the int-only leading prefix).
--   * v3 (this version): added INCLUDE(base_premium), enabling Index Only
--     Scan and removing the heap-fetch step entirely.

CREATE TABLE plan_pricing_row_per_age (
  zip_code     INT     NOT NULL,
  plan_year    INT     NOT NULL,
  plan_id      TEXT    NOT NULL,
  fips_code    INT     NOT NULL,
  age          INT     NOT NULL,
  base_premium NUMERIC NOT NULL,
  rating_area  TEXT,
  state_code   TEXT
);

CREATE UNIQUE INDEX plan_pricing_row_per_age_pkey
  ON plan_pricing_row_per_age (zip_code, plan_year, age, plan_id, fips_code)
  INCLUDE (base_premium);

ALTER TABLE plan_pricing_row_per_age
  ADD CONSTRAINT plan_pricing_row_per_age_pkey
  PRIMARY KEY USING INDEX plan_pricing_row_per_age_pkey;
