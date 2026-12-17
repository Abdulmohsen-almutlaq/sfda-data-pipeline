"""Preserve successful CSVs and validate their receipts before uploading."""

import csv
import hashlib
import json
import re
import shutil
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

from ...schema import csv_fields

if TYPE_CHECKING:
    from ...pipeline import ScrapeSummary


@dataclass(frozen=True)
class ArchivedRun:
    receipt: dict
    columns: list[str]
    rows: list[dict]
    row_hashes: list[str]

    @property
    def run_id(self) -> str:
        return self.receipt["scrape_run_id"]


def _validate_run_id(run_id: str) -> None:
    """Require a generated run ID before using it as a directory name."""
    if not isinstance(run_id, str) or not re.fullmatch(r"sfda_[0-9a-f]{32}", run_id):
        raise ValueError("Invalid scrape run ID")


def _file_hash(path: Path) -> str:
    """Hash the exact file bytes using bounded memory."""
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def archive_successful_run(output: Path, summary: "ScrapeSummary") -> Path:
    """Keep the exact successful export and a receipt for retrying uploads."""
    if not summary.is_complete:
        raise ValueError("Only a complete scrape can be archived for upload")
    _validate_run_id(summary.scrape_run_id)
    folder = output.parent / "runs" / summary.scrape_run_id
    folder.mkdir(parents=True, exist_ok=False)
    archived = folder / "sfda_drugs.csv"
    shutil.copyfile(output, archived)
    receipt = {
        "scrape_run_id": summary.scrape_run_id,
        "scraped_at": summary.scraped_at,
        "rows": summary.drugs,
        "sha256": _file_hash(archived),
        "is_full_scrape": summary.is_full_scrape,
    }
    (folder / "success.json").write_text(json.dumps(receipt, indent=2), encoding="utf-8")
    return archived


def load_archived_run(path: Path) -> ArchivedRun:
    """Validate the receipt, file checksum and row metadata before connecting."""
    receipt = json.loads((path.parent / "success.json").read_text(encoding="utf-8"))
    scope = receipt.get("is_full_scrape")
    if scope is not None and not isinstance(scope, bool):
        raise ValueError("Invalid full-scrape flag in success receipt")
    run_id = receipt["scrape_run_id"]
    _validate_run_id(run_id)
    if _file_hash(path) != receipt["sha256"]:
        raise ValueError("Archived CSV no longer matches the successful scrape")
    columns, rows = _read_completed_csv(path, run_id)
    if len(rows) != receipt["rows"] or any(
        row["scraped_at"] != receipt["scraped_at"] for row in rows
    ):
        raise ValueError("CSV metadata does not match the success receipt")
    return ArchivedRun(receipt, columns, rows, [_row_hash(row) for row in rows])


def _read_completed_csv(path: Path, run_id: str) -> tuple[list[str], list[dict]]:
    """Require complete rows from a single successful, timezone-aware run."""
    with path.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        columns = reader.fieldnames or []
        if len(columns) != len(set(columns)):
            raise ValueError("CSV contains duplicate column names")
        if {"source_row_number", "source_row_hash"}.intersection(columns):
            raise ValueError("CSV contains reserved upload columns")
        if not set(csv_fields(0)).issubset(columns):
            raise ValueError("CSV is missing required drug or run metadata columns")
        rows = list(reader)
    if not rows:
        raise ValueError("Cannot upload an empty scrape")

    timestamps = set()
    for number, row in enumerate(rows, 1):
        if None in row or any(value is None for value in row.values()):
            raise ValueError(f"CSV row {number} is malformed")
        if row["scrape_run_id"] != run_id or row["detail_status"] != "ok":
            raise ValueError(f"CSV row {number} does not belong to a successful run")
        timestamp = datetime.fromisoformat(row["scraped_at"])
        if timestamp.utcoffset() is None:
            raise ValueError(f"CSV row {number} has no timestamp timezone")
        timestamps.add(timestamp)
    if len(timestamps) != 1:
        raise ValueError("Scrape rows have inconsistent collection timestamps")
    return columns, rows


def _row_hash(row: dict) -> str:
    """Fingerprint source values consistently across repeated uploads."""
    canonical = json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
