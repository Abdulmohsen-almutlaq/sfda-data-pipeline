"""Write staged scrape records to a CSV using atomic replacement."""

import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from ...schema import csv_fields, manufacturer_fields


def export_csv(stage: Path, output: Path, max_manufacturers: int) -> None:
    columns = csv_fields(max_manufacturers)
    with TemporaryDirectory(dir=output.parent) as folder:
        pending_csv = Path(folder) / output.name
        with stage.open(encoding="utf-8") as source, pending_csv.open(
            "w", encoding="utf-8-sig", newline=""
        ) as destination:
            writer = csv.DictWriter(
                destination, fieldnames=columns, restval="null", extrasaction="ignore"
            )
            writer.writeheader()
            for line in source:
                row = json.loads(line)
                for index, (name, country) in enumerate(row.pop("_manufacturers", []), 1):
                    name_key, country_key = manufacturer_fields(index)
                    row[name_key] = name
                    row[country_key] = country
                writer.writerow({
                    key: value for key, value in row.items() if value and value.strip()
                })
        pending_csv.replace(output)
