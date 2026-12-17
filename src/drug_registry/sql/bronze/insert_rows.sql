INSERT INTO bronze.sfda_drugs ({columns})
VALUES ({values})
ON CONFLICT (scrape_run_id, source_row_number) DO NOTHING;
