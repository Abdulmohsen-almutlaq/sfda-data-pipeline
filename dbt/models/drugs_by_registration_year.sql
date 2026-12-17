-- Count each latest drug description once; NULL groups unknown registration years.
SELECT
    LEFT(registration_date_inferred, 4)::INTEGER AS registration_year,
    COUNT(*) AS drug_count
FROM {{ ref('latest_drugs') }}
GROUP BY 1
