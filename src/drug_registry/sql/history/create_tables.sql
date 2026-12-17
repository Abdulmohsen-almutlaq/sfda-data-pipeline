-- Serialize initial history table creation and imports across processes.
SELECT pg_advisory_xact_lock(724915352);

CREATE TABLE IF NOT EXISTS public.scrape_run (
    scrape_run_id TEXT PRIMARY KEY,
    scraped_at TIMESTAMPTZ NOT NULL,
    row_count BIGINT NOT NULL CHECK (row_count > 0),
    source_csv_sha256 TEXT NOT NULL,
    imported_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Old runs keep unknown scope until independently confirmed.
ALTER TABLE public.scrape_run ADD COLUMN IF NOT EXISTS is_full_scrape BOOLEAN;

CREATE TABLE IF NOT EXISTS public.drug_scrape_history (
    scrape_run_id TEXT NOT NULL REFERENCES public.scrape_run(scrape_run_id),
    source_row_number BIGINT NOT NULL CHECK (source_row_number > 0),
    drug_id BIGINT NOT NULL REFERENCES public.dim_drug(drug_id),
    price TEXT NOT NULL,
    authorization_status TEXT NOT NULL,
    marketing_status TEXT NOT NULL,
    detail_status TEXT NOT NULL,
    source_row_hash TEXT NOT NULL,
    PRIMARY KEY (scrape_run_id, source_row_number)
);

CREATE INDEX IF NOT EXISTS drug_scrape_history_drug_id_idx
ON public.drug_scrape_history (drug_id, scrape_run_id);
