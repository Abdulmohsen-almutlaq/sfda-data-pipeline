-- One latest observation per descriptive drug ID, including deterministic ties.
SELECT DISTINCT ON (h.drug_id)
    d.*,
    h.scrape_run_id,
    h.source_row_number,
    h.price,
    h.authorization_status,
    h.marketing_status,
    h.detail_status,
    r.scraped_at,
    registration.registration_date_inferred
FROM {{ source('registry', 'drug_scrape_history') }} AS h
JOIN {{ source('registry', 'dim_drug') }} AS d ON d.drug_id = h.drug_id
LEFT JOIN {{ ref('registration_dates') }} AS registration ON registration.drug_id = d.drug_id
JOIN {{ source('registry', 'scrape_run') }} AS r ON r.scrape_run_id = h.scrape_run_id
ORDER BY h.drug_id, r.scraped_at DESC, r.imported_at DESC,
         h.scrape_run_id DESC, h.source_row_number DESC
