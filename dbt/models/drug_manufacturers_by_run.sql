-- Read each run's source slots; the cumulative bridge cannot represent history.
WITH slots AS (
    SELECT
        b.scrape_run_id,
        b.source_row_number,
        TRIM(slot.value) AS manufacturer_name,
        TRIM(to_jsonb(b) ->> REGEXP_REPLACE(slot.key, '_name$', '_country')) AS country
    FROM {{ source('raw_registry', 'sfda_drugs') }} AS b
    CROSS JOIN LATERAL jsonb_each_text(to_jsonb(b)) AS slot
    WHERE slot.key ~ '^Manufacturer(_[0-9]+)?_name$'
      AND LOWER(TRIM(slot.value)) NOT IN ('', 'null')
), normalized AS (
    SELECT
        scrape_run_id,
        source_row_number,
        manufacturer_name,
        CASE WHEN LOWER(COALESCE(country, '')) IN ('', 'null')
            THEN NULL ELSE country END AS country
    FROM slots
)
SELECT DISTINCT
    h.scrape_run_id,
    h.drug_id,
    m.manufacturer_id,
    s.manufacturer_name,
    INITCAP(LOWER(s.country)) AS manufacturer_country
FROM normalized AS s
JOIN {{ source('registry', 'drug_scrape_history') }} AS h
    ON h.scrape_run_id = s.scrape_run_id
    AND h.source_row_number = s.source_row_number
LEFT JOIN {{ source('registry', 'dim_manufacturer') }} AS m
    ON m.manufacturer_name = s.manufacturer_name
    AND m.manufacturer_country = COALESCE(s.country, 'null')
