
import argparse
from pathlib import Path

from drug_registry.exports.postgres.bronze import upload_completed_run


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path, help="Archived successful run CSV")
    args = parser.parse_args()
    result = upload_completed_run(args.csv)
    print(f"Bronze and drug_scrape_history contain {result.rows} rows for run {result.run_id}.")


if __name__ == "__main__":
    main()
