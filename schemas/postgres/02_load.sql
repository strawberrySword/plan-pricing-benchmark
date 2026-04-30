-- Phase 2 — Bulk load via COPY. No indexes/constraints beyond PKs are
-- present yet; PKs are necessary because COPY enforces them but indexes
-- are added in 03_indexes.sql to keep the bulk-load fast.
--
-- All paths are inside the container (/data is bind-mounted from
-- final-project/data, /sql from schemas/postgres).

\set ON_ERROR_STOP on
\timing on

\echo '--> age_curve'
COPY age_curve (state, age, factor)
  FROM '/data/derived/age_curve.csv'
  WITH (FORMAT csv, HEADER true);

\echo '--> cdc_plans'
COPY cdc_plans (id, state, year, service_area_id, actively_marketed, is_active)
  FROM '/data/derived/cdc_filtered/plans.csv'
  WITH (FORMAT csv, HEADER true);

\echo '--> cdc_pricings'
COPY cdc_pricings
  FROM '/data/derived/cdc_filtered/pricings.csv'
  WITH (FORMAT csv, HEADER true);

\echo '--> cdc_zip_counties'
COPY cdc_zip_counties (rating_area_id, year, county_id, zip_code_id)
  FROM '/data/derived/cdc_filtered/zip_counties.csv'
  WITH (FORMAT csv, HEADER true);

\echo '--> cdc_service_area_zip_counties'
COPY cdc_service_area_zip_counties (service_area_id, county_id, zip_code_id, year)
  FROM '/data/derived/cdc_filtered/service_area_zip_counties.csv'
  WITH (FORMAT csv, HEADER true);

\echo '--> sf_plan_pricing_zip (cell 2)'
COPY sf_plan_pricing_zip (state_code, fips_code, zip_code, plan_id, rating_area, base_premium, plan_year)
  FROM '/data/derived/denormalized.csv'
  WITH (FORMAT csv, HEADER true);

\echo '--> plan_pricing_row_per_age (cell 3) — this is the slow one (~267M rows)'
-- CSV column order is (zip_code, plan_year, plan_id, age, base_premium, fips_code, rating_area, state_code).
-- Table column order is different (fips_code before age) so we list the columns explicitly.
COPY plan_pricing_row_per_age (zip_code, plan_year, plan_id, age, base_premium, fips_code, rating_area, state_code)
  FROM '/data/derived/row_per_age.csv'
  WITH (FORMAT csv, HEADER true);

\echo '--> plan_pricing_col_per_age (cell 5)'
COPY plan_pricing_col_per_age
  FROM '/data/derived/col_per_age.csv'
  WITH (FORMAT csv, HEADER true);

\echo 'COPY phase complete.'
