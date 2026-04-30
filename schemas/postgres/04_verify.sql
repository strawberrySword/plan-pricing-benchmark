-- Phase 2 — Row-count verification. Numbers should match phase-1 actuals
-- (plan.md "Status (2026-04-25)" → "Actuals" table) plus the post-filter
-- CDC inputs from filter_cdc.py.

\set ON_ERROR_STOP on
\pset format aligned

SELECT 'age_curve'                        AS table, COUNT(*) AS rows FROM age_curve
UNION ALL SELECT 'cdc_plans',                       COUNT(*) FROM cdc_plans
UNION ALL SELECT 'cdc_pricings',                    COUNT(*) FROM cdc_pricings
UNION ALL SELECT 'cdc_zip_counties',                COUNT(*) FROM cdc_zip_counties
UNION ALL SELECT 'cdc_service_area_zip_counties',   COUNT(*) FROM cdc_service_area_zip_counties
UNION ALL SELECT 'sf_plan_pricing_zip (cell 2)',    COUNT(*) FROM sf_plan_pricing_zip
UNION ALL SELECT 'plan_pricing_row_per_age (3)',    COUNT(*) FROM plan_pricing_row_per_age
UNION ALL SELECT 'plan_pricing_col_per_age (5)',    COUNT(*) FROM plan_pricing_col_per_age
ORDER BY 1;

\echo
\echo 'Storage size per table (heap + indexes + toast):'
SELECT
  relname,
  pg_size_pretty(pg_total_relation_size(c.oid))                               AS total_size,
  pg_size_pretty(pg_relation_size(c.oid))                                     AS heap_size,
  pg_size_pretty(pg_indexes_size(c.oid))                                      AS index_size
FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = 'public' AND c.relkind = 'r'
ORDER BY pg_total_relation_size(c.oid) DESC;
