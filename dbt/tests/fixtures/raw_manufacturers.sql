SELECT
    'r1'::TEXT AS scrape_run_id, 1::BIGINT AS source_row_number,
    'India Maker'::TEXT AS "Manufacturer_name", 'India'::TEXT AS "Manufacturer_country",
    'India Maker'::TEXT AS "Manufacturer_2_name", 'India'::TEXT AS "Manufacturer_2_country",
    'German Maker'::TEXT AS "Manufacturer_3_name", 'Germany'::TEXT AS "Manufacturer_3_country"
UNION ALL
SELECT 'r2', 1, 'German Maker', 'Germany', NULL, NULL, NULL, NULL
