"""Read and update persistent manufacturer IDs in CSV files."""

import csv
from pathlib import Path

from ..files.safe_write import file_lock, write_table


def read_manufacturer_dimension(path: Path) -> tuple[str, list[dict]]:
    if not path.exists():
        return "manufacturer_id", []

    with path.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        columns = reader.fieldnames or []
        identifier = "manufacturer_id"
        if "manufacturer_key" in columns:
            identifier = "manufacturer_key"
        expected = {identifier, "manufacturer_name", "manufacturer_country"}
        if len(columns) != len(expected) or set(columns) != expected:
            raise ValueError(f"Unexpected manufacturer dimension columns in {path}")
        rows = []
        for number, row in enumerate(reader, 1):
            if None in row or any(value is None for value in row.values()):
                raise ValueError(f"Malformed row {number} in {path}")
            rows.append(row)

    identifiers = set()
    identities = set()
    for row in rows:
        key = int(row[identifier])
        identity = (
            row["manufacturer_name"].strip(),
            row["manufacturer_country"].strip(),
        )
        if key < 1 or key in identifiers or identity in identities:
            raise ValueError(f"Duplicate or invalid manufacturer entry in {path}")
        identifiers.add(key)
        identities.add(identity)
    return identifier, rows


def manufacturer_pairs(row: dict) -> set[tuple[str, str]]:
    manufacturers = set()
    for column, name in row.items():
        if not isinstance(column, str):
            raise ValueError("Malformed manufacturer CSV row")
        if not column.startswith("Manufacturer") or not column.endswith("_name"):
            continue
        country_column = column.removesuffix("_name") + "_country"
        country = row.get(country_column)
        if not isinstance(name, str) or not isinstance(country, str):
            raise ValueError("Missing manufacturer name or country field")
        name, country = name.strip(), country.strip()
        if name.lower() in {"", "null"}:
            continue
        if country.lower() in {"", "null"}:
            country = "null"
        manufacturers.add((name, country))
    return manufacturers


def update_manufacturer_dimension(drugs_csv: Path, dimension_csv: Path) -> int:
    dimension_csv.parent.mkdir(parents=True, exist_ok=True)
    lock_path = dimension_csv.with_name(dimension_csv.name + ".lock")
    with file_lock(lock_path, "Manufacturer dimension is locked"):
        identifier, rows = read_manufacturer_dimension(dimension_csv)
        existing = {
            (row["manufacturer_name"].strip(), row["manufacturer_country"].strip())
            for row in rows
        }
        incoming = set()
        with drugs_csv.open(encoding="utf-8-sig", newline="") as source:
            for row in csv.DictReader(source):
                incoming.update(manufacturer_pairs(row))
        new_manufacturers = sorted(incoming - existing)
        next_identifier = max((int(row[identifier]) for row in rows), default=0) + 1
        for key, (name, country) in enumerate(new_manufacturers, next_identifier):
            rows.append(
                {
                    identifier: str(key),
                    "manufacturer_name": name,
                    "manufacturer_country": country,
                }
            )

        if not new_manufacturers and dimension_csv.exists():
            return 0

        write_table(
            dimension_csv,
            [identifier, "manufacturer_name", "manufacturer_country"],
            rows,
        )
        return len(new_manufacturers)
