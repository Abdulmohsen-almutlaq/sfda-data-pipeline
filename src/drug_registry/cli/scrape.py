"""Run scraping and database upload without interactive prompts."""

import argparse
import asyncio
import sys
from pathlib import Path

from ..exports.files.archive import archive_successful_run
from ..exports.files.safe_write import file_lock
from ..exports.postgres.bronze import upload_completed_run
from ..exports.postgres.dimensions import import_dimensions
from ..pipeline import scrape


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--start", type=int, default=0, help="First page, starting at zero"
    )
    parser.add_argument(
        "--end", type=int, help="Last page inclusive; omit for all remaining pages"
    )
    parser.add_argument("--concurrency", type=int, default=20)
    parser.add_argument("--output", type=Path, default=Path("output/sfda_drugs.csv"))
    args = parser.parse_args()
    output = args.output.with_suffix(".csv")
    output.parent.mkdir(parents=True, exist_ok=True)
    lock_path = output.with_suffix(".scrape.lock")
    try:
        with file_lock(lock_path, "Another scrape is running or a lock remains"):
            summary = asyncio.run(
                scrape(args.start, args.end, args.concurrency, output)
            )
            archived = archive_successful_run(output, summary)
            print(f"Successful run archived at {archived}", flush=True)
            print("SFDA loading dimensions and snapshot into PostgreSQL", flush=True)
            import_dimensions(output.parent)
            result = upload_completed_run(archived)
            print(f"Uploaded {result.rows} drugs for run {result.run_id}.", flush=True)
        return 0
    except KeyboardInterrupt:
        print("Scraping interrupted.", file=sys.stderr)
        return 130
    except Exception as error:
        print(f"Scrape or upload failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
