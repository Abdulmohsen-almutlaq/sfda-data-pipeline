"""Protect concurrent exports and replace CSVs only after writing succeeds."""

import csv
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory


@contextmanager
def file_lock(path: Path, message: str) -> Iterator[None]:
    try:
        lock = path.open("x")
    except FileExistsError as error:
        raise RuntimeError(f"{message}: {path}") from error
    try:
        with lock:
            yield
    finally:
        path.unlink()


def write_table(path: Path, columns: list[str], rows: list[dict]) -> None:
    with TemporaryDirectory(dir=path.parent) as folder:
        pending = Path(folder) / path.name
        with pending.open("w", encoding="utf-8-sig", newline="") as destination:
            writer = csv.DictWriter(destination, fieldnames=columns)
            writer.writeheader()
            writer.writerows(rows)
        pending.replace(path)
