"""Match source drug descriptions and store each run's observations."""

from datetime import datetime

import psycopg
from psycopg import sql

from ...database import load_query
from ..dimensions.drugs import DRUG_FIELDS
from ..files.archive import ArchivedRun


def _save_run(cursor: psycopg.Cursor, run: ArchivedRun) -> None:
    run_id = run.run_id
    metadata = (
        datetime.fromisoformat(run.receipt["scraped_at"]),
        len(run.rows), run.receipt["sha256"],
        run.receipt.get("is_full_scrape"),
    )
    cursor.execute(load_query("history", "select_run.sql"), (run_id,))
    existing = cursor.fetchone()
    if existing is not None:
        scope_conflict = (
            existing[3] is not None and metadata[3] is not None
            and existing[3] != metadata[3]
        )
        if existing[:3] != metadata[:3] or scope_conflict:
            raise ValueError("Existing scrape run metadata differs from the saved run")
    cursor.execute(load_query("history", "insert_run.sql"), (run_id, *metadata))


def save_scrape_history(cursor: psycopg.Cursor, run: ArchivedRun) -> None:
    if len(run.rows) != len(run.row_hashes):
        raise ValueError("Every source row must have a hash")
    cursor.execute(load_query("history", "create_tables.sql"))
    observations = _build_observations(cursor, run)
    _save_run(cursor, run)

    run_id = run.run_id
    cursor.execute(load_query("history", "select_rows.sql"), (run_id,))
    expected = {row[0]: row for row in observations}
    for row in cursor.fetchall():
        if expected.get(row[0]) != row:
            raise ValueError("Existing drug scrape history differs from the saved run")

    cursor.executemany(
        load_query("history", "insert_rows.sql"),
        ((run_id, *row) for row in observations),
    )
    cursor.execute(load_query("history", "count_rows.sql"), (run_id,))
    if cursor.fetchone()[0] != len(run.rows):
        raise ValueError(f"Drug scrape history verification failed for {run_id}")


def _build_observations(cursor: psycopg.Cursor, run: ArchivedRun) -> list[tuple]:
    cursor.execute(load_query(
        "dimensions", "select_dimension.sql",
        table=sql.Identifier("dim_drug"),
        columns=sql.SQL(", ").join(map(sql.Identifier, ["drug_id", *DRUG_FIELDS])),
    ))
    drug_ids = {}
    for drug_id, *description in cursor.fetchall():
        identity = tuple(description)
        if identity in drug_ids:
            raise ValueError("Drug dimension contains duplicate descriptions")
        drug_ids[identity] = drug_id

    observations = []
    for number, (row, digest) in enumerate(zip(run.rows, run.row_hashes), 1):
        identity = tuple(row[field].strip() for field in DRUG_FIELDS)
        if identity not in drug_ids:
            raise ValueError(
                f"CSV row {number} has no matching drug dimension. "
                "Import the dimension CSVs before retrying the upload."
            )
        observations.append((
            number, drug_ids[identity], row["price"],
            row["detail_authorization_status"], row["detail_marketing_status"],
            row["detail_status"], digest,
        ))
    return observations
