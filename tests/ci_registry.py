"""Load two synthetic records through the production CSV import path for dbt."""

import csv
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from drug_registry.exports.dimensions.drugs import update_dimensions
from drug_registry.exports.files.archive import archive_successful_run
from drug_registry.exports.postgres.bronze import upload_completed_run
from drug_registry.exports.postgres.dimensions import import_dimensions
from drug_registry.pipeline import ScrapeSummary
from drug_registry.schema import csv_fields


def main():
    if os.getenv("POSTGRES_DB") != "sfda_ci" or os.getenv("DATABASE_URL"):
        raise SystemExit("This fixture requires the isolated sfda_ci database.")
    summary = ScrapeSummary(drugs=2, is_full_scrape=True)
    with TemporaryDirectory() as folder:
        path = Path(folder) / "sample.csv"
        fields = csv_fields(1)
        with path.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields, restval="null")
            writer.writeheader()
            for i, country in enumerate(("Saudi Arabia", "Germany"), 1):
                writer.writerow(
                    {
                        "scrape_run_id": summary.scrape_run_id,
                        "scraped_at": summary.scraped_at,
                        "detail_status": "ok",
                        "detail_register_number": f"CI-{i}",
                        "trade_name": f"Sample {i}",
                        "scientific_name": "Example",
                        "Manufacturer_name": f"Maker {i}",
                        "Manufacturer_country": country,
                        "price": "10",
                    }
                )
        update_dimensions(path)
        import_dimensions(path.parent)
        upload_completed_run(archive_successful_run(path, summary))


if __name__ == "__main__":
    main()
