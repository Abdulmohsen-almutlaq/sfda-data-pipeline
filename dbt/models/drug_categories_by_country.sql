WITH categories AS (
    SELECT
        drug_id,
        manufacturer_country,
        NULLIF(UPPER(TRIM(detail_atc_code_1)), 'NULL') AS atc_code
    FROM {{ ref('manufacturer_portfolio') }}

    UNION

    SELECT
        drug_id,
        manufacturer_country,
        NULLIF(UPPER(TRIM(detail_atc_code_2)), 'NULL') AS atc_code
    FROM {{ ref('manufacturer_portfolio') }}
), known_codes AS (
    SELECT
        drug_id,
        manufacturer_country,
        NULLIF(atc_code, '') AS atc_code
    FROM categories
), grouped AS (
    SELECT
        drug_id,
        COALESCE(
            NULLIF(NULLIF(LOWER(TRIM(manufacturer_country)), ''), 'null'),
            'unknown'
        ) AS manufacturer_country,
        atc_code
    FROM known_codes
    WHERE atc_code IS NOT NULL

    UNION

    SELECT
        drug_id,
        COALESCE(
            NULLIF(NULLIF(LOWER(TRIM(manufacturer_country)), ''), 'null'),
            'unknown'
        ) AS manufacturer_country,
        'Unknown' AS atc_code
    FROM known_codes
    GROUP BY drug_id, manufacturer_country
    HAVING COUNT(atc_code) = 0
)
SELECT
    manufacturer_country,
    atc_code,
    COUNT(DISTINCT drug_id) AS drug_count
FROM grouped
GROUP BY manufacturer_country, atc_code
