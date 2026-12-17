"""Upload a validated archive to Bronze and history in one transaction."""

from dataclasses import dataclass
from pathlib import Path

import psycopg
from psycopg import sql

from ...database import connection_string, load_query
from ..files.archive import ArchivedRun, load_archived_run
from ..files.safe_write import file_lock
from .history import save_scrape_history


@dataclass(frozen=True)
class UploadResult:
    run_id: str
    rows: int


def upload_completed_run(path: Path) -> UploadResult:
    lock_path = path.parent / ".upload.lock"
    with file_lock(lock_path, "Upload already running or lock remains"):
        run = load_archived_run(path)
        with (
            psycopg.connect(connection_string(), connect_timeout=10) as connection,
            connection.cursor() as cursor,
        ):
            _save_bronze_rows(cursor, run)
            save_scrape_history(cursor, run)
        return UploadResult(run.run_id, len(run.rows))


def _prepare_table(cursor: psycopg.Cursor, columns: list[str]) -> None:
    cursor.execute(load_query("bronze", "create_tables.sql"))
    for name in columns:
        if name not in {"scrape_run_id", "scraped_at"}:
            cursor.execute(
                load_query("bronze", "add_column.sql", column=sql.Identifier(name))
            )


def _check_existing_rows(cursor: psycopg.Cursor, run: ArchivedRun) -> None:
    cursor.execute(load_query("bronze", "select_rows.sql"), (run.run_id,))
    for number, digest in cursor:
        if not 1 <= number <= len(run.row_hashes):
            raise ValueError("Existing Bronze data contains unexpected row numbers")
        if run.row_hashes[number - 1] != digest:
            raise ValueError("Existing Bronze data differs from the saved run")


def _save_bronze_rows(cursor: psycopg.Cursor, run: ArchivedRun) -> None:
    _prepare_table(cursor, run.columns)
    _check_existing_rows(cursor, run)
    output_columns = [*run.columns, "source_row_number", "source_row_hash"]
    statement = load_query(
        "bronze",
        "insert_rows.sql",
        columns=sql.SQL(", ").join(map(sql.Identifier, output_columns)),
        values=sql.SQL(", ").join(sql.Placeholder() for _ in output_columns),
    )
    batch = (
        tuple(row[name] for name in run.columns) + (number, digest)
        for number, (row, digest) in enumerate(zip(run.rows, run.row_hashes), 1)
    )
    cursor.executemany(statement, batch)
    cursor.execute(load_query("bronze", "count_rows.sql"), (run.run_id,))
    total = cursor.fetchone()[0]
    if total != len(run.rows):
        raise ValueError(
            f"Bronze verification failed for {run.run_id}: "
            f"expected {len(run.rows)} rows, found {total}"
        )
