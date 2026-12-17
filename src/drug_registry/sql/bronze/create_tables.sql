-- Serialize initial schema creation and subsequent uploads.
SELECT pg_advisory_xact_lock(724915350);

CREATE SCHEMA IF NOT EXISTS bronze;

CREATE TABLE IF NOT EXISTS bronze.sfda_drugs (
    scrape_run_id TEXT NOT NULL,
    scraped_at TIMESTAMPTZ NOT NULL,
    source_row_number BIGINT NOT NULL CHECK (source_row_number > 0),
    source_row_hash TEXT NOT NULL,
    PRIMARY KEY (scrape_run_id, source_row_number)
);

LOCK TABLE bronze.sfda_drugs IN ACCESS EXCLUSIVE MODE;
