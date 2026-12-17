"""Import dimension CSVs atomically without changing existing ID meanings."""

import csv
from pathlib import Path

import psycopg
from psycopg import sql

from ...database import connection_string, load_query
from ..dimensions.drugs import DRUG_FIELDS
from ..dimensions.manufacturers import read_manufacturer_dimension


def _read_csv(path: Path, fields: list[str]) -> list[tuple[str, ...]]:
    with path.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        if reader.fieldnames != fields:
            raise ValueError(f"Unexpected columns in {path}")
        rows = []
        for number, row in enumerate(reader, 1):
            if None in row or any(value is None for value in row.values()):
                raise ValueError(f"Malformed row {number} in {path}")
            rows.append(tuple(row[field] for field in fields))
        return rows


def _read_manufacturers(path: Path) -> list[tuple[str, ...]]:
    """Read manufacturer values in database order, accepting the legacy ID header."""
    if not path.is_file():
        raise FileNotFoundError(path)
    id_column, rows = read_manufacturer_dimension(path)
    return [
        (row[id_column], row["manufacturer_name"], row["manufacturer_country"])
        for row in rows
    ]


def _import_dimension(
    cursor: psycopg.Cursor,
    table: str,
    fields: list[str],
    rows: list[tuple[str, ...]],
) -> None:
    """Check incoming identities and insert new IDs; leave matching rows alone."""
    incoming = {}
    for row in rows:
        try:
            identifier = int(row[0])
        except ValueError as error:
            raise ValueError(f"Invalid ID {row[0]!r} in {table}") from error
        if not 1 <= identifier <= 9223372036854775807:
            raise ValueError(f"ID {row[0]!r} in {table} must be a positive BIGINT")
        if identifier in incoming:
            raise ValueError(f"Duplicate ID {identifier} in {table}")
        incoming[identifier] = row[1:]
    if not incoming:
        return

    identifiers = {
        "table": sql.Identifier(table),
        "columns": sql.SQL(", ").join(map(sql.Identifier, fields)),
        "primary_key": sql.Identifier(fields[0]),
    }
    cursor.execute(load_query(
        "dimensions", "select_incoming.sql", **identifiers,
    ), (list(incoming),))
    for identifier, *description in cursor:
        if incoming[identifier] != tuple(description):
            raise ValueError(f"ID {identifier} in {table} conflicts with PostgreSQL")

    cursor.executemany(load_query(
        "dimensions", "insert_dimension.sql", **identifiers,
        values=sql.SQL(", ").join(sql.Placeholder() for _ in fields),
    ), ((identifier, *description) for identifier, description in incoming.items()))


def import_dimensions(folder: Path) -> dict[str, int]:
    """Import all three CSVs in one transaction, preserving IDs and old links.

    Repeated imports skip matching rows and reject conflicting descriptions.
    Any failure rolls back schema changes, dimensions, and links together.
    """
    drug_fields = ["drug_id", *DRUG_FIELDS]
    drugs = _read_csv(folder / "dim_drug.csv", drug_fields)
    manufacturers = _read_manufacturers(folder / "dim_manufacturer.csv")
    links = _read_csv(
        folder / "bridge_drug_manufacturer.csv", ["drug_id", "manufacturer_id"]
    )

    with psycopg.connect(connection_string(), connect_timeout=10) as connection:
        with connection.cursor() as cursor:
            cursor.execute(load_query("dimensions", "create_tables.sql"))
            _import_dimension(cursor, "dim_drug", drug_fields, drugs)
            _import_dimension(
                cursor, "dim_manufacturer",
                ["manufacturer_id", "manufacturer_name", "manufacturer_country"],
                manufacturers,
            )
            cursor.executemany(load_query("dimensions", "insert_links.sql"), links)
            cursor.execute(load_query("dimensions", "count_rows.sql"))
            counts = dict(cursor.fetchall())
    return counts
