-- A successful upload must preserve every source row in its run.
SELECT r.scrape_run_id, r.row_count, COUNT(h.source_row_number) AS observed_rows
FROM {{ source('registry', 'scrape_run') }} AS r
LEFT JOIN {{ source('registry', 'drug_scrape_history') }} AS h
    ON h.scrape_run_id = r.scrape_run_id
GROUP BY r.scrape_run_id, r.row_count
HAVING r.row_count <> COUNT(h.source_row_number)
