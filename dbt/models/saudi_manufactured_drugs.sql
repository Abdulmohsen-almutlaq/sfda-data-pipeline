-- Include mixed-country production when the latest scrape records a Saudi maker.
SELECT d.*
FROM {{ ref('latest_drugs') }} AS d
WHERE EXISTS (
    SELECT 1
    FROM {{ ref('drug_manufacturers_by_run') }} AS m
    WHERE m.drug_id = d.drug_id
      AND m.scrape_run_id = d.scrape_run_id
      AND LOWER(TRIM(m.manufacturer_country)) = 'saudi arabia'
)
