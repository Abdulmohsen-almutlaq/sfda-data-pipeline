SELECT source_row_number, drug_id, price, authorization_status,
       marketing_status, detail_status, source_row_hash
FROM public.drug_scrape_history
WHERE scrape_run_id = %s;
