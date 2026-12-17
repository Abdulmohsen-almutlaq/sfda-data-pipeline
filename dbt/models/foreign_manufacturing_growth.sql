WITH previous_counts AS (
    SELECT
        *,
        LAG(scrape_run_id) OVER runs AS previous_run_id,
        LAG(scraped_at) OVER runs AS previous_scraped_at,
        LAG(manufacturer_count) OVER runs AS previous_manufacturer_count,
        LAG(product_count) OVER runs AS previous_product_count
    FROM {{ ref('foreign_manufacturing_counts') }}
    WHERE is_full_scrape IS TRUE
    WINDOW runs AS (
        PARTITION BY manufacturer_country
        ORDER BY scraped_at, imported_at, scrape_run_id
    )
)
SELECT
    c.*,
    p.previous_run_id,
    p.previous_scraped_at,
    p.previous_manufacturer_count,
    p.previous_product_count,
    c.manufacturer_count - p.previous_manufacturer_count AS manufacturer_growth,
    c.product_count - p.previous_product_count AS product_growth,
    ROUND(100.0 * (c.manufacturer_count - p.previous_manufacturer_count)
        / NULLIF(p.previous_manufacturer_count, 0), 2) AS manufacturer_growth_pct,
    ROUND(100.0 * (c.product_count - p.previous_product_count)
        / NULLIF(p.previous_product_count, 0), 2) AS product_growth_pct,
    CASE
        WHEN c.is_full_scrape IS NULL THEN 'scope_unknown'
        WHEN NOT c.is_full_scrape THEN 'partial_scrape'
        WHEN p.previous_run_id IS NULL THEN 'first_full_scrape'
        ELSE 'comparable'
    END AS comparison_status
FROM {{ ref('foreign_manufacturing_counts') }} AS c
LEFT JOIN previous_counts AS p
    ON p.scrape_run_id = c.scrape_run_id
    AND p.manufacturer_country = c.manufacturer_country
