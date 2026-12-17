"""Read-only exports from the registry's dbt models."""

import codecs
import csv
import io
import os
from collections.abc import Iterable
from contextlib import closing
from dataclasses import dataclass
from itertools import islice
from pathlib import Path

import psycopg2
from psycopg2 import sql

PROJECT = Path(__file__).resolve().parents[1] / "dbt"
MODELS = frozenset(path.stem for path in (PROJECT / "models").glob("*.sql"))
MAX_ROWS = 20_000
MAX_BYTES = 16 * 1024 * 1024
PREVIEW_ROWS = 5
TOO_LARGE = "Result too large. Select fewer columns or filter rows."


INTERNAL_COLUMNS = frozenset(
    {
        "drug_id",
        "manufacturer_id",
        "scrape_run_id",
        "previous_run_id",
        "source_row_number",
    }
)


def export_columns(columns: Iterable[str], include_internal_ids: bool) -> list[str]:
    """Apply presentation defaults after SQL joins, filters and calculations."""
    selected = [
        name
        for name in columns
        if include_internal_ids or name.casefold() not in INTERNAL_COLUMNS
    ]
    if not selected:
        raise ValueError(
            "Select business columns or set include_internal_ids=true for a technical export."
        )
    return selected


@dataclass(frozen=True, slots=True)
class Export:
    data: bytes
    columns: list[str]
    preview: list[list[str | None]]
    row_count: int


class _CsvBuffer(io.BytesIO):
    def write(self, data: bytes) -> int:
        if self.tell() + len(data) > MAX_BYTES:
            raise ValueError(TOO_LARGE)
        return super().write(data)


def _connect():
    return psycopg2.connect(
        host=os.environ["POSTGRES_HOST"],
        port=os.environ["POSTGRES_PORT"],
        dbname=os.environ["POSTGRES_DB"],
        user="sfda_csv_reader",
        password=os.environ["POSTGRES_PASSWORD"],
        connect_timeout=5,
        options="-c default_transaction_read_only=on -c statement_timeout=15000",
    )


def check_reader() -> None:
    with closing(_connect()) as conn, conn.cursor() as cur:
        cur.execute("SELECT 1 FROM analytics.latest_drugs LIMIT 0")


def _validate_selection(model: str, columns: list[str] | None):
    if model not in MODELS:
        raise ValueError("Choose a model returned by list.")
    if columns and len(set(columns)) != len(columns):
        raise ValueError("Select each column only once.")


def _copy_statement(model: str, columns: list[str], filters: dict[str, str]):
    fields = sql.SQL(", ").join(map(sql.Identifier, columns))
    query = sql.SQL("SELECT {} FROM {}").format(
        fields, sql.Identifier("analytics", model)
    )
    if filters:
        query += sql.SQL(" WHERE ") + sql.SQL(" AND ").join(
            sql.SQL("{} = {}").format(sql.Identifier(key), sql.Literal(value))
            for key, value in filters.items()
        )
    # One extra row detects overflow without counting or running the query twice.
    return sql.SQL(
        "COPY ({} LIMIT {}) TO STDOUT WITH (FORMAT CSV, HEADER, ENCODING 'UTF8')"
    ).format(query, sql.Literal(MAX_ROWS + 1))


def export_csv(
    model: str,
    columns: list[str] | None = None,
    filters: dict[str, str] | None = None,
    *,
    include_internal_ids: bool = False,
) -> Export:
    _validate_selection(model, columns)
    with _CsvBuffer() as output:
        output.write(codecs.BOM_UTF8)
        with closing(_connect()) as conn, conn.cursor() as cur:
            if not columns:
                cur.execute(
                    sql.SQL("SELECT * FROM {} LIMIT 0").format(
                        sql.Identifier("analytics", model)
                    )
                )
                columns = [col.name for col in cur.description]
            fields = export_columns(columns, include_internal_ids)
            cur.copy_expert(_copy_statement(model, fields, filters or {}), output)
            count = cur.rowcount
        if count > MAX_ROWS:
            raise ValueError(TOO_LARGE)
        output.seek(0)
        with io.TextIOWrapper(output, encoding="utf-8-sig", newline="") as stream:
            # PostgreSQL quotes empty strings and leaves SQL NULL unquoted.
            rows = csv.reader(stream, quoting=csv.QUOTE_NOTNULL)
            headers = next(rows)
            preview = list(islice(rows, PREVIEW_ROWS))
            return Export(output.getvalue(), headers, preview, count)
