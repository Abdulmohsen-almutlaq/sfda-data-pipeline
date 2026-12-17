"""Maintain drug description IDs and drug/manufacturer links in CSV files."""

import csv
from dataclasses import dataclass
from pathlib import Path

from ...schema import RUN_FIELDS, csv_fields
from ..files.safe_write import file_lock, write_table
from .manufacturers import (
    manufacturer_pairs,
    read_manufacturer_dimension,
    update_manufacturer_dimension,
)

DRUG_FIELDS = [
    column
    for column in csv_fields(0)
    if column
    not in {
        "price",
        "detail_status",
        "detail_authorization_status",
        "detail_marketing_status",
        *RUN_FIELDS,
    }
]
LINK_FIELDS = ["drug_id", "manufacturer_id"]


@dataclass(frozen=True)
class DimensionUpdates:
    manufacturers: int
    drugs: int
    links: int


def _read_table(path: Path, columns: list[str]) -> list[dict]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        if reader.fieldnames != columns:
            raise ValueError(f"Unexpected columns in {path}")
        rows = []
        for number, row in enumerate(reader, 1):
            if None in row or any(value is None for value in row.values()):
                raise ValueError(f"Malformed row {number} in {path}")
            rows.append(row)
        return rows


def _update_drugs_and_links(drugs_csv: Path) -> tuple[int, int]:
    drug_path = drugs_csv.parent / "dim_drug.csv"
    link_path = drugs_csv.parent / "bridge_drug_manufacturer.csv"
    manufacturer_column, manufacturers = read_manufacturer_dimension(
        drugs_csv.parent / "dim_manufacturer.csv"
    )
    manufacturer_ids = {
        (row["manufacturer_name"].strip(), row["manufacturer_country"].strip()): row[
            manufacturer_column
        ]
        for row in manufacturers
    }
    drugs = _read_table(drug_path, ["drug_id", *DRUG_FIELDS])
    links = _read_table(link_path, LINK_FIELDS)
    drug_ids = {
        tuple(row[column] for column in DRUG_FIELDS): row["drug_id"] for row in drugs
    }
    existing_ids = {int(row["drug_id"]) for row in drugs}
    if len(drug_ids) != len(drugs) or len(existing_ids) != len(drugs):
        raise ValueError("Drug dimension contains duplicate IDs or descriptions")
    if any(identifier < 1 for identifier in existing_ids):
        raise ValueError("Drug IDs must be positive")

    relationships = {(row["drug_id"], row["manufacturer_id"]) for row in links}
    valid_drugs = {row["drug_id"] for row in drugs}
    valid_manufacturers = set(manufacturer_ids.values())
    for drug_id, manufacturer_id in relationships:
        if drug_id not in valid_drugs or manufacturer_id not in valid_manufacturers:
            raise ValueError("Manufacturer bridge contains an unknown dimension ID")
    if len(relationships) != len(links):
        raise ValueError("Manufacturer bridge contains duplicate links")

    old_drugs, old_links = len(drugs), len(links)
    next_id = max(existing_ids, default=0) + 1
    with drugs_csv.open(encoding="utf-8-sig", newline="") as source:
        for record in csv.DictReader(source):
            if record.get("detail_status") != "ok":
                continue
            description = tuple(record[column].strip() for column in DRUG_FIELDS)
            if description not in drug_ids:
                drug_id = str(next_id)
                drug_ids[description] = drug_id
                drugs.append(
                    {"drug_id": drug_id, **dict(zip(DRUG_FIELDS, description))}
                )
                next_id += 1
            drug_id = drug_ids[description]
            for manufacturer in sorted(manufacturer_pairs(record)):
                manufacturer_id = manufacturer_ids[manufacturer]
                relationship = (drug_id, manufacturer_id)
                if relationship not in relationships:
                    links.append(
                        {"drug_id": drug_id, "manufacturer_id": manufacturer_id}
                    )
                    relationships.add(relationship)

    # Write dimensions before links so interrupted updates can be retried safely.
    if len(drugs) != old_drugs or not drug_path.exists():
        write_table(drug_path, ["drug_id", *DRUG_FIELDS], drugs)
    if len(links) != old_links or not link_path.exists():
        write_table(link_path, LINK_FIELDS, links)
    return len(drugs) - old_drugs, len(links) - old_links


def update_dimensions(drugs_csv: Path) -> DimensionUpdates:
    lock_path = drugs_csv.parent / "dimensions.lock"
    with file_lock(lock_path, "Dimensions are being updated"):
        manufacturers = update_manufacturer_dimension(
            drugs_csv, drugs_csv.parent / "dim_manufacturer.csv"
        )
        drugs, links = _update_drugs_and_links(drugs_csv)
        return DimensionUpdates(manufacturers, drugs, links)
