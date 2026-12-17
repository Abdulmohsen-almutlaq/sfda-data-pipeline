

import argparse
from pathlib import Path

from drug_registry.exports.postgres.dimensions import import_dimensions


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, nargs="?", default=Path("output"))
    args = parser.parse_args()
    for table, count in import_dimensions(args.folder).items():
        print(f"public.{table}: {count} rows")


if __name__ == "__main__":
    main()
