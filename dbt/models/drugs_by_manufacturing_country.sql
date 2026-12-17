-- Count each drug once per country recorded in that drug's latest scrape.
SELECT
    COALESCE(INITCAP(NULLIF(NULLIF(LOWER(TRIM(m.manufacturer_country)), ''), 'null')),
             'Unknown') AS manufacturer_country,
    COUNT(DISTINCT d.drug_id) AS drug_count
FROM {{ ref('latest_drugs') }} AS d
LEFT JOIN {{ ref('drug_manufacturers_by_run') }} AS m
    ON m.drug_id = d.drug_id
    AND m.scrape_run_id = d.scrape_run_id
GROUP BY 1
