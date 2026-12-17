# SFDA drug registry database reference

This reference was checked against the local PostgreSQL database on 2026-12-04. It is a snapshot; consult the live catalog and model SQL for changes. No credentials or row data are included. For code, see `src/drug_registry/sql/`, `src/drug_registry/schema.py`, and `dbt/models/`. dbt descriptions and tests are in `dbt/models/schema.yml` and `unit_tests.yml`.

## How to read the data

- `drug_id` identifies a distinct complete drug description, not a unique registration number. Registration numbers repeat, and description changes can create new IDs.
- A `scrape_run_id` identifies a scrape. `(scrape_run_id, source_row_number)` identifies an observed source row. `scraped_at` is collection start; `imported_at` is database import time.
- `is_full_scrape` is true for confirmed full, false for explicitly partial, and SQL NULL for unknown. Historical comparisons require confirmed full runs.
- `public.bridge_drug_manufacturer` accumulates observed links across runs. For per-run relationships use `analytics.drug_manufacturers_by_run` and join on **both** `drug_id` and `scrape_run_id`. That model combines source rows for the same drug and run; it does not preserve an individual source row. A drug's latest observation can predate the globally latest scrape.
- Manufacturer country is a recorded manufacturing location, not ownership, MAH location, ingredient origin, import volume, capacity, sales or local-content percentage. `detail_marketing_company` is the MAH; `detail_agents` is a separate source field, potentially containing multiple agents.
- Source text can contain the literal string `null`, distinct from SQL NULL. Country/name spelling variants can represent separate identities. View nullability in the catalog does not itself establish a dbt guarantee; check tests and source constraints.
- `registration_date_inferred` is TEXT: `YYYY-MM-DD`, `YYYY`, or SQL NULL. Ten-digit numbers use the first six digits as DDMMYY with 20YY and calendar validation. Numeric legacy `sequence-company-YY` uses 00–49 as 2000–2049 and 50–99 as 1950–1999. These assumptions are not confirmed by SFDA; H and unrecognized numbers return NULL. Future inferred dates may be data issues.

## Source tables

### `public.dim_drug`

One row per descriptive drug identity. `drug_id` is its primary key; all other columns below are source text, not cleaned or guaranteed to be medically standardized.

| Column | Meaning |
| --- | --- |
| `scientific_name`, `trade_name` | Source scientific and trade names. |
| `strength`, `dosage_form` | Source strength and dosage form. |
| `detail_register_number` | Source registration number; can repeat. |
| `detail_strength_unit` | Reported unit for strength. |
| `detail_route_of_administration` | Reported administration route. |
| `detail_size`, `detail_size_unit` | Reported product size and unit. |
| `detail_package_type`, `detail_package_size` | Reported packaging type and size. |
| `detail_legal_status`, `detail_product_control` | Source legal status and product-control text. |
| `detail_distribution_site` | Source distribution-site text. |
| `detail_shelf_life`, `detail_storage_conditions` | Reported shelf life and storage conditions. |
| `detail_marketing_company`, `detail_country_of_marketing_company` | Marketing company (MAH) and its reported country. |
| `detail_agents` | Complete source agent field; names may be combined. |
| `detail_atc_code_1`, `detail_atc_code_2` | Reported ATC codes. |
| `detail_description_code` | Source description code; its external meaning is not established here. |

### Other source tables

| Table | Column meanings and grain |
| --- | --- |
| `public.dim_manufacturer` | `manufacturer_id` is the key; `manufacturer_name` and `manufacturer_country` form the stored name/location identity. |
| `public.bridge_drug_manufacturer` | One accumulated `drug_id`, `manufacturer_id` pair; not dated. Both columns are foreign keys. |
| `public.scrape_run` | One run: key `scrape_run_id`, `scraped_at`, `row_count`, `source_csv_sha256` (archive integrity hash), `imported_at`, `is_full_scrape`. |
| `public.drug_scrape_history` | One source row per run: `scrape_run_id`, `source_row_number`, `drug_id`, text `price`, `authorization_status`, `marketing_status`, `detail_status`, and `source_row_hash`. The run/row pair is the key. |
| `bronze.sfda_drugs` | One archived raw source row per run, keyed by `scrape_run_id` and `source_row_number`. Includes `scraped_at`, `source_row_hash`, source fields, `detail_authorization_status`, `detail_marketing_status`, and dynamically added `Manufacturer_name`/`Manufacturer_country`, `Manufacturer_2_name`/`Manufacturer_2_country`, etc. PostgreSQL identifiers with capitals need double quotes. New slots and source fields can be added. |

## Analytics views

| View | Grain and meaning |
| --- | --- |
| `analytics.registration_dates` | One row per dimension drug: `drug_id`, original `detail_register_number`, and `registration_date_inferred`. |
| `analytics.manufacturer_portfolio` | Distinct latest drug/manufacturer relationships with drug name, registration, dosage, strength and ATC fields; same drug/run combines source rows. Drugs without a recorded manufacturer are excluded. |
| `analytics.drug_categories_by_country` | Distinct drug-description counts by lowercased manufacturing country and full ATC code from either ATC field. Unknown countries and missing codes are labeled; drugs without a recorded manufacturer are excluded. Counts across categories/countries are not additive. |
| `analytics.latest_drugs` | Latest observation per descriptive `drug_id`: all dimension columns plus `scrape_run_id`, `source_row_number`, `price`, `authorization_status`, `marketing_status`, `detail_status`, `scraped_at`, `registration_date_inferred`. |
| `analytics.saudi_manufactured_drugs` | Same columns as `latest_drugs`; at least one Saudi manufacturer recorded in that drug's latest run. Mixed Saudi/foreign production included. |
| `analytics.foreign_manufactured_drugs` | Same columns as `latest_drugs`; all recorded manufacturing countries in that drug's latest run are known and foreign. Unknown/missing locations and Saudi-mixed drugs excluded. |
| `analytics.drug_manufacturers_by_run` | Distinct `scrape_run_id`, `drug_id`, `manufacturer_id`, `manufacturer_name`, `manufacturer_country` relationship observed in raw slots. `manufacturer_id` is a matched dimension identity; unmatched cases can be NULL. |
| `analytics.drugs_by_registration_year` | `registration_year`, `drug_count` for latest descriptions; year is inferred, NULL means unknown. |
| `analytics.drugs_by_manufacturing_country` | `manufacturer_country`, `drug_count`, using each drug's latest run; a drug counts once per country, so country totals are not additive. `Unknown` includes missing information. |
| `analytics.saudi_drugs_by_agent` | `agent`, `drug_count` for Saudi-manufactured latest drugs; complete agent strings remain grouped. |
| `analytics.saudi_manufacturers_product_counts` | `manufacturer_id`, `manufacturer_name`, `product_count`, `total_saudi_manufacturers`; uses accumulated bridge and qualifying drugs with all recorded countries Saudi. |
| `analytics.foreign_manufacturing_counts` | One foreign country/run: `scrape_run_id`, `scraped_at`, `imported_at`, `is_full_scrape`, `manufacturer_country`, `manufacturer_count`, `product_count`; includes zeroes for countries absent in a run. |
| `analytics.foreign_manufacturing_growth` | Counts columns above plus `previous_run_id`, `previous_scraped_at`, `previous_manufacturer_count`, `previous_product_count`, `manufacturer_growth`, `product_growth`, `manufacturer_growth_pct`, `product_growth_pct`, `comparison_status`. Comparisons use confirmed full runs; first, partial and unknown-scope runs are labeled, and zero baselines have NULL percentages. |

## Live column catalog

The catalog below records column names, PostgreSQL types, and catalog nullability at the snapshot date. It is generated from `information_schema.columns`; SQL views can report nullable even where source constraints or dbt tests require a value.

### `analytics.drug_categories_by_country`

| Column | Type | Nullable |
| --- | --- | --- |
| `manufacturer_country` | text | yes |
| `atc_code` | text | yes |
| `drug_count` | bigint | yes |

### `analytics.drug_manufacturers_by_run`

| Column | Type | Nullable |
| --- | --- | --- |
| `scrape_run_id` | text | yes |
| `drug_id` | bigint | yes |
| `manufacturer_id` | bigint | yes |
| `manufacturer_name` | text | yes |
| `manufacturer_country` | text | yes |

### `analytics.drugs_by_manufacturing_country`

| Column | Type | Nullable |
| --- | --- | --- |
| `manufacturer_country` | text | yes |
| `drug_count` | bigint | yes |

### `analytics.drugs_by_registration_year`

| Column | Type | Nullable |
| --- | --- | --- |
| `registration_year` | integer | yes |
| `drug_count` | bigint | yes |

### `analytics.foreign_manufactured_drugs`

| Column | Type | Nullable |
| --- | --- | --- |
| `drug_id` | bigint | yes |
| `scientific_name` | text | yes |
| `trade_name` | text | yes |
| `strength` | text | yes |
| `dosage_form` | text | yes |
| `detail_register_number` | text | yes |
| `detail_strength_unit` | text | yes |
| `detail_route_of_administration` | text | yes |
| `detail_size` | text | yes |
| `detail_size_unit` | text | yes |
| `detail_package_type` | text | yes |
| `detail_package_size` | text | yes |
| `detail_legal_status` | text | yes |
| `detail_product_control` | text | yes |
| `detail_distribution_site` | text | yes |
| `detail_shelf_life` | text | yes |
| `detail_storage_conditions` | text | yes |
| `detail_marketing_company` | text | yes |
| `detail_country_of_marketing_company` | text | yes |
| `detail_agents` | text | yes |
| `detail_atc_code_1` | text | yes |
| `detail_atc_code_2` | text | yes |
| `detail_description_code` | text | yes |
| `scrape_run_id` | text | yes |
| `source_row_number` | bigint | yes |
| `price` | text | yes |
| `authorization_status` | text | yes |
| `marketing_status` | text | yes |
| `detail_status` | text | yes |
| `scraped_at` | timestamp with time zone | yes |
| `registration_date_inferred` | text | yes |

### `analytics.foreign_manufacturing_counts`

| Column | Type | Nullable |
| --- | --- | --- |
| `scrape_run_id` | text | yes |
| `scraped_at` | timestamp with time zone | yes |
| `imported_at` | timestamp with time zone | yes |
| `is_full_scrape` | boolean | yes |
| `manufacturer_country` | text | yes |
| `manufacturer_count` | bigint | yes |
| `product_count` | bigint | yes |

### `analytics.foreign_manufacturing_growth`

| Column | Type | Nullable |
| --- | --- | --- |
| `scrape_run_id` | text | yes |
| `scraped_at` | timestamp with time zone | yes |
| `imported_at` | timestamp with time zone | yes |
| `is_full_scrape` | boolean | yes |
| `manufacturer_country` | text | yes |
| `manufacturer_count` | bigint | yes |
| `product_count` | bigint | yes |
| `previous_run_id` | text | yes |
| `previous_scraped_at` | timestamp with time zone | yes |
| `previous_manufacturer_count` | bigint | yes |
| `previous_product_count` | bigint | yes |
| `manufacturer_growth` | bigint | yes |
| `product_growth` | bigint | yes |
| `manufacturer_growth_pct` | numeric | yes |
| `product_growth_pct` | numeric | yes |
| `comparison_status` | text | yes |

### `analytics.latest_drugs`

| Column | Type | Nullable |
| --- | --- | --- |
| `drug_id` | bigint | yes |
| `scientific_name` | text | yes |
| `trade_name` | text | yes |
| `strength` | text | yes |
| `dosage_form` | text | yes |
| `detail_register_number` | text | yes |
| `detail_strength_unit` | text | yes |
| `detail_route_of_administration` | text | yes |
| `detail_size` | text | yes |
| `detail_size_unit` | text | yes |
| `detail_package_type` | text | yes |
| `detail_package_size` | text | yes |
| `detail_legal_status` | text | yes |
| `detail_product_control` | text | yes |
| `detail_distribution_site` | text | yes |
| `detail_shelf_life` | text | yes |
| `detail_storage_conditions` | text | yes |
| `detail_marketing_company` | text | yes |
| `detail_country_of_marketing_company` | text | yes |
| `detail_agents` | text | yes |
| `detail_atc_code_1` | text | yes |
| `detail_atc_code_2` | text | yes |
| `detail_description_code` | text | yes |
| `scrape_run_id` | text | yes |
| `source_row_number` | bigint | yes |
| `price` | text | yes |
| `authorization_status` | text | yes |
| `marketing_status` | text | yes |
| `detail_status` | text | yes |
| `scraped_at` | timestamp with time zone | yes |
| `registration_date_inferred` | text | yes |

### `analytics.manufacturer_portfolio`

| Column | Type | Nullable |
| --- | --- | --- |
| `manufacturer_id` | bigint | yes |
| `manufacturer_name` | text | yes |
| `manufacturer_country` | text | yes |
| `drug_id` | bigint | yes |
| `trade_name` | text | yes |
| `scientific_name` | text | yes |
| `detail_register_number` | text | yes |
| `dosage_form` | text | yes |
| `strength` | text | yes |
| `detail_atc_code_1` | text | yes |
| `detail_atc_code_2` | text | yes |

### `analytics.registration_dates`

| Column | Type | Nullable |
| --- | --- | --- |
| `drug_id` | bigint | yes |
| `detail_register_number` | text | yes |
| `registration_date_inferred` | text | yes |

### `analytics.saudi_drugs_by_agent`

| Column | Type | Nullable |
| --- | --- | --- |
| `agent` | text | yes |
| `drug_count` | bigint | yes |

### `analytics.saudi_manufactured_drugs`

| Column | Type | Nullable |
| --- | --- | --- |
| `drug_id` | bigint | yes |
| `scientific_name` | text | yes |
| `trade_name` | text | yes |
| `strength` | text | yes |
| `dosage_form` | text | yes |
| `detail_register_number` | text | yes |
| `detail_strength_unit` | text | yes |
| `detail_route_of_administration` | text | yes |
| `detail_size` | text | yes |
| `detail_size_unit` | text | yes |
| `detail_package_type` | text | yes |
| `detail_package_size` | text | yes |
| `detail_legal_status` | text | yes |
| `detail_product_control` | text | yes |
| `detail_distribution_site` | text | yes |
| `detail_shelf_life` | text | yes |
| `detail_storage_conditions` | text | yes |
| `detail_marketing_company` | text | yes |
| `detail_country_of_marketing_company` | text | yes |
| `detail_agents` | text | yes |
| `detail_atc_code_1` | text | yes |
| `detail_atc_code_2` | text | yes |
| `detail_description_code` | text | yes |
| `scrape_run_id` | text | yes |
| `source_row_number` | bigint | yes |
| `price` | text | yes |
| `authorization_status` | text | yes |
| `marketing_status` | text | yes |
| `detail_status` | text | yes |
| `scraped_at` | timestamp with time zone | yes |
| `registration_date_inferred` | text | yes |

### `analytics.saudi_manufacturers_product_counts`

| Column | Type | Nullable |
| --- | --- | --- |
| `manufacturer_id` | bigint | yes |
| `manufacturer_name` | text | yes |
| `product_count` | bigint | yes |
| `total_saudi_manufacturers` | bigint | yes |

### `bronze.sfda_drugs`

| Column | Type | Nullable |
| --- | --- | --- |
| `scrape_run_id` | text | no |
| `scraped_at` | timestamp with time zone | no |
| `source_row_number` | bigint | no |
| `source_row_hash` | text | no |
| `scientific_name` | text | yes |
| `trade_name` | text | yes |
| `strength` | text | yes |
| `dosage_form` | text | yes |
| `price` | text | yes |
| `detail_register_number` | text | yes |
| `detail_strength_unit` | text | yes |
| `detail_route_of_administration` | text | yes |
| `detail_size` | text | yes |
| `detail_size_unit` | text | yes |
| `detail_package_type` | text | yes |
| `detail_package_size` | text | yes |
| `detail_legal_status` | text | yes |
| `detail_product_control` | text | yes |
| `detail_distribution_site` | text | yes |
| `detail_shelf_life` | text | yes |
| `detail_storage_conditions` | text | yes |
| `Manufacturer_name` | text | yes |
| `Manufacturer_country` | text | yes |
| `Manufacturer_2_name` | text | yes |
| `Manufacturer_2_country` | text | yes |
| `Manufacturer_3_name` | text | yes |
| `Manufacturer_3_country` | text | yes |
| `detail_marketing_company` | text | yes |
| `detail_country_of_marketing_company` | text | yes |
| `detail_agents` | text | yes |
| `detail_atc_code_1` | text | yes |
| `detail_atc_code_2` | text | yes |
| `detail_description_code` | text | yes |
| `detail_authorization_status` | text | yes |
| `detail_marketing_status` | text | yes |
| `detail_status` | text | yes |

### `public.bridge_drug_manufacturer`

| Column | Type | Nullable |
| --- | --- | --- |
| `drug_id` | bigint | no |
| `manufacturer_id` | bigint | no |

### `public.dim_drug`

| Column | Type | Nullable |
| --- | --- | --- |
| `drug_id` | bigint | no |
| `scientific_name` | text | no |
| `trade_name` | text | no |
| `strength` | text | no |
| `dosage_form` | text | no |
| `detail_register_number` | text | no |
| `detail_strength_unit` | text | no |
| `detail_route_of_administration` | text | no |
| `detail_size` | text | no |
| `detail_size_unit` | text | no |
| `detail_package_type` | text | no |
| `detail_package_size` | text | no |
| `detail_legal_status` | text | no |
| `detail_product_control` | text | no |
| `detail_distribution_site` | text | no |
| `detail_shelf_life` | text | no |
| `detail_storage_conditions` | text | no |
| `detail_marketing_company` | text | no |
| `detail_country_of_marketing_company` | text | no |
| `detail_agents` | text | no |
| `detail_atc_code_1` | text | no |
| `detail_atc_code_2` | text | no |
| `detail_description_code` | text | no |

### `public.dim_manufacturer`

| Column | Type | Nullable |
| --- | --- | --- |
| `manufacturer_id` | bigint | no |
| `manufacturer_name` | text | no |
| `manufacturer_country` | text | no |

### `public.drug_scrape_history`

| Column | Type | Nullable |
| --- | --- | --- |
| `scrape_run_id` | text | no |
| `source_row_number` | bigint | no |
| `drug_id` | bigint | no |
| `price` | text | no |
| `authorization_status` | text | no |
| `marketing_status` | text | no |
| `detail_status` | text | no |
| `source_row_hash` | text | no |

### `public.scrape_run`

| Column | Type | Nullable |
| --- | --- | --- |
| `scrape_run_id` | text | no |
| `scraped_at` | timestamp with time zone | no |
| `row_count` | bigint | no |
| `source_csv_sha256` | text | no |
| `imported_at` | timestamp with time zone | no |
| `is_full_scrape` | boolean | yes |
