-- Phase 2 — Indexes added after bulk COPY (queries.md §"Indexes (PG, cell 1
-- only)" + plan.md cell 2/5 indexes). PKs already exist from 01_schema.sql.

\set ON_ERROR_STOP on
\timing on

\echo '--> Cell 1 indexes (CDC join path)'
CREATE INDEX cdc_pricings_plan_id_year_idx
  ON cdc_pricings (plan_id, year);

CREATE INDEX cdc_zip_counties_rating_area_year_idx
  ON cdc_zip_counties (rating_area_id, year);

CREATE INDEX cdc_service_area_sa_year_idx
  ON cdc_service_area_zip_counties (service_area_id, year);

CREATE INDEX cdc_service_area_zip_year_idx
  ON cdc_service_area_zip_counties (zip_code_id, year);

\echo '--> Cell 2 indexes (production prisma — sf_plan_pricing_zip)'
CREATE INDEX sf_plan_pricing_zip_zipCode_idx
  ON sf_plan_pricing_zip (zip_code);

CREATE INDEX sf_plan_pricing_zip_zipCode_planYear_idx
  ON sf_plan_pricing_zip (zip_code, plan_year);

CREATE INDEX sf_plan_pricing_zip_plan_year_idx
  ON sf_plan_pricing_zip (plan_year);

CREATE INDEX sf_plan_pricing_zip_state_plan_year_idx
  ON sf_plan_pricing_zip (state_code, plan_year);

\echo '--> Cell 5 secondary index (zip + year point lookup, plan_id agnostic)'
CREATE INDEX plan_pricing_col_per_age_zip_year_idx
  ON plan_pricing_col_per_age (zip_code, plan_year);

-- Cell 3's PK is a covering UNIQUE INDEX promoted to PRIMARY KEY in
-- 01_schema.sql: keys (zip_code, plan_year, age, plan_id, fips_code) plus
-- INCLUDE(base_premium). Single-point query is an Index Only Scan — no
-- heap fetch, no extra index needed.

\echo '--> ANALYZE all tables'
ANALYZE age_curve;
ANALYZE cdc_plans;
ANALYZE cdc_pricings;
ANALYZE cdc_zip_counties;
ANALYZE cdc_service_area_zip_counties;
ANALYZE sf_plan_pricing_zip;
ANALYZE plan_pricing_row_per_age;
ANALYZE plan_pricing_col_per_age;

\echo 'Index + ANALYZE phase complete.'
