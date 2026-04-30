# Storage snapshot — phase 5

Captured via `pg_relation_size` / `pg_indexes_size` / `pg_total_relation_size`. `approx_rows` from `pg_class.reltuples` (planner's estimate, refreshed by ANALYZE).


| table | role | approx_rows | heap | indexes | total |
|---|---|---:|---:|---:|---:|
| `age_curve` | shared / cells 1+2 | 3,315 | 144.0KB | 152.0KB | 336.0KB |
| `cdc_plans` | cell 1 | 9,147 | 688.0KB | 528.0KB | 1.2MB |
| `cdc_pricings` | cell 1 | 50,271 | 24.6MB | 4.3MB | 28.9MB |
| `cdc_zip_counties` | cell 1 | 50,588 | 2.5MB | 2.9MB | 5.5MB |
| `cdc_service_area_zip_counties` | cell 1 | 328,853 | 19.0MB | 31.3MB | 50.3MB |
| `sf_plan_pricing_zip` | cell 2 | 4,103,298 | 299.6MB | 390.9MB | 690.7MB |
| `plan_pricing_row_per_age` | cell 3 | 266,684,512 | 20.2GB | 20.7GB | 41.0GB |
| `plan_pricing_col_per_age` | cell 5 | 4,100,309 | 2.4GB | 286.2MB | 2.7GB |
