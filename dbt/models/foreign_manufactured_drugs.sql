-- Require every recorded manufacturing country to be known and outside Saudi Arabia.
WITH foreign_drugs AS (
    SELECT scrape_run_id, drug_id
    FROM {{ ref('drug_manufacturers_by_run') }}
    GROUP BY scrape_run_id, drug_id
    HAVING BOOL_AND(COALESCE(
        LOWER(TRIM(manufacturer_country)) NOT IN ('', 'null', 'saudi arabia'),
        FALSE
    ))
)
SELECT d.*
FROM {{ ref('latest_drugs') }} AS d
JOIN foreign_drugs AS f
    ON f.drug_id = d.drug_id
    AND f.scrape_run_id = d.scrape_run_id
