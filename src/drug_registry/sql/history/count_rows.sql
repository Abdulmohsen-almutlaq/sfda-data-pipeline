SELECT COUNT(*)
FROM public.drug_scrape_history
WHERE scrape_run_id = %s;
