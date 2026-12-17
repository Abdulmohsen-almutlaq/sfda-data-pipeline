SELECT source_row_number, source_row_hash
FROM bronze.sfda_drugs
WHERE scrape_run_id = %s;
