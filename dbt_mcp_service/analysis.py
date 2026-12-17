"""Generate both the inline answer and CSV from a single native dbt show call."""

import csv
import io
import json
from collections.abc import Iterator
from itertools import chain, islice
from typing import Any

from .exports import MAX_BYTES, MAX_ROWS, TOO_LARGE, export_columns
from .guard import compile_select

INLINE_ROWS = 100
INLINE_BYTES = 48_000
Record = dict[str, Any]
Report = tuple[Record, bytes]


def _unique_fields(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Use unique aliases for all result columns.")
    return result


def _report_query(sql_query: str, limit: int) -> str:
    if not 1 <= limit <= MAX_ROWS:
        raise ValueError(f"Limit must be between 1 and {MAX_ROWS}.")
    select = compile_select(sql_query)
    # Preserve PostgreSQL field names, nulls and text identifiers through dbt's
    # preview formatter. Bound the result before it reaches the CLI's stdout.
    return f"""
        SELECT CASE WHEN sum(octet_length(payload)) OVER () <= {MAX_BYTES}
                    THEN payload END AS report_row
        FROM (
            SELECT row_to_json(report)::text AS payload
            FROM ({select}) AS report
            LIMIT {limit + 1}
        ) AS bounded
    """


def _show_rows(output: str) -> list[Record]:
    try:
        return json.loads(output)["show"]
    except (ValueError, KeyError, TypeError):
        # Avoid forwarding CLI logs, compiled SQL or local paths to remote callers.
        raise ValueError(
            "dbt show failed. Check PostgreSQL syntax, columns and data types."
        ) from None


def _decode_row(row: Record) -> Record:
    if row["report_row"] is None:
        raise ValueError(TOO_LARGE)
    return json.loads(row["report_row"], object_pairs_hook=_unique_fields)


def _render_csv(
    records: Iterator[Record], truncated: bool, include_internal_ids: bool
) -> Report:
    """Serialize once, keeping the preview and byte counters local to this call."""
    first = next(records, None)
    if first is None:
        return {"columns": [], "rows": [], "row_count": 0, "inline_complete": True}, b""

    columns = export_columns(first, include_internal_ids)
    inline = []
    with (
        io.BytesIO() as data,
        io.TextIOWrapper(
            data, encoding="utf-8-sig", newline="", write_through=True
        ) as stream,
    ):
        writer = csv.writer(stream)
        writer.writerow(columns)
        for count, record in enumerate(chain((first,), records), 1):
            values = [record[name] for name in columns]
            writer.writerow(values)
            if data.tell() > MAX_BYTES:
                raise ValueError(TOO_LARGE)
            if count <= INLINE_ROWS and data.tell() <= INLINE_BYTES:
                inline.append(values)
        return {
            "columns": columns,
            "rows": inline,
            "row_count": count,
            "inline_complete": len(inline) == count,
            "limit_reached": truncated,
        }, data.getvalue()


def format_report(
    output: str, limit: int, *, include_internal_ids: bool = False
) -> Report:
    """Transform dbt output into an inline answer and the corresponding CSV."""
    rows = _show_rows(output)
    truncated = len(rows) > limit
    if truncated and limit == MAX_ROWS:
        raise ValueError(TOO_LARGE)
    records = map(_decode_row, islice(rows, limit))
    return _render_csv(records, truncated, include_internal_ids)


async def run_report(
    native_show, sql_query: str, limit: int, *, include_internal_ids: bool = False
) -> Report:
    query = _report_query(sql_query, limit)
    output = await native_show(sql_query=query, limit=limit + 1)
    return format_report(output, limit, include_internal_ids=include_internal_ids)
