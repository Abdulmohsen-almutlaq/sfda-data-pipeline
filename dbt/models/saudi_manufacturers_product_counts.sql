-- All recorded manufacturers of a qualifying product must be located in KSA.
-- This reports locations, not ownership or evidence of every manufacturing stage.
SELECT
    m.manufacturer_id,
    m.manufacturer_name,
    COUNT(*) AS product_count,
    COUNT(*) OVER () AS total_saudi_manufacturers
FROM {{ source('registry', 'bridge_drug_manufacturer') }} AS b
JOIN {{ source('registry', 'dim_manufacturer') }} AS m
    ON m.manufacturer_id = b.manufacturer_id
WHERE b.drug_id IN (
    SELECT drug_id
    FROM {{ source('registry', 'drug_scrape_history') }}
)
AND b.drug_id IN (
    SELECT b2.drug_id
    FROM {{ source('registry', 'bridge_drug_manufacturer') }} AS b2
    JOIN {{ source('registry', 'dim_manufacturer') }} AS m2
        ON m2.manufacturer_id = b2.manufacturer_id
    GROUP BY b2.drug_id
    HAVING BOOL_AND(
        COALESCE(LOWER(TRIM(m2.manufacturer_country)), '') = 'saudi arabia'
    )
)
GROUP BY m.manufacturer_id, m.manufacturer_name
