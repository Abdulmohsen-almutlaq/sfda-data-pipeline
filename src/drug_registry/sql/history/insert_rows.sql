INSERT INTO public.drug_scrape_history (
    scrape_run_id, source_row_number, drug_id, price,
    authorization_status, marketing_status, detail_status, source_row_hash
)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
ON CONFLICT (scrape_run_id, source_row_number) DO NOTHING;
