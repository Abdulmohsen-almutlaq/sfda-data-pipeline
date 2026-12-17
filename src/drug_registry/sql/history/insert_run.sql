INSERT INTO public.scrape_run (
    scrape_run_id, scraped_at, row_count, source_csv_sha256, is_full_scrape
)
VALUES (%s, %s, %s, %s, %s)
ON CONFLICT (scrape_run_id) DO UPDATE
SET is_full_scrape = COALESCE(scrape_run.is_full_scrape, EXCLUDED.is_full_scrape);
