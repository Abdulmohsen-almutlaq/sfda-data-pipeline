SELECT scraped_at, row_count, source_csv_sha256, is_full_scrape
FROM public.scrape_run
WHERE scrape_run_id = %s;
