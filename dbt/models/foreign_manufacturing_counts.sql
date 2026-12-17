WITH counts AS (
    SELECT
        scrape_run_id,
        manufacturer_country,
        COUNT(DISTINCT manufacturer_id) AS manufacturer_count,
        COUNT(DISTINCT drug_id) AS product_count
    FROM {{ ref('drug_manufacturers_by_run') }}
    WHERE manufacturer_country IS NOT NULL
      AND LOWER(manufacturer_country) <> 'saudi arabia'
    GROUP BY scrape_run_id, manufacturer_country
), countries AS (
    SELECT DISTINCT manufacturer_country FROM counts
)
SELECT
    r.scrape_run_id,
    r.scraped_at,
    r.imported_at,
    r.is_full_scrape,
    c.manufacturer_country,
    COALESCE(n.manufacturer_count, 0) AS manufacturer_count,
    COALESCE(n.product_count, 0) AS product_count
FROM {{ source('registry', 'scrape_run') }} AS r
CROSS JOIN countries AS c
LEFT JOIN counts AS n
    ON n.scrape_run_id = r.scrape_run_id
    AND n.manufacturer_country = c.manufacturer_country
