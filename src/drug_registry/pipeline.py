"""Coordinate bounded page fetching and reliable CSV export."""

import asyncio
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import monotonic
from typing import TextIO
from uuid import uuid4

import httpx
from rich.panel import Panel
from rich.progress import (
    BarColumn,
    Progress,
    TextColumn,
    TimeElapsedColumn,
    TimeRemainingColumn,
)

from .api.client import request_html
from .api.pages import scrape_page
from .cli.console import console
from .exports.dimensions.drugs import update_dimensions
from .exports.files.scrape import export_csv
from .parsers.drugs import discover_last_page
from .schema import BASE_URL, csv_fields


@dataclass
class ScrapeSummary:
    """Run identity, collection start time and accumulated export counts."""

    scrape_run_id: str = field(default_factory=lambda: f"sfda_{uuid4().hex}")
    scraped_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds")
    )

    drugs: int = 0
    failed_details: int = 0
    failed_pages: int = 0
    max_manufacturers: int = 0
    new_manufacturers: int = 0
    new_drugs: int = 0
    new_links: int = 0
    is_full_scrape: bool | None = None

    @property
    def is_complete(self) -> bool:
        """A successful run contains records and has no request failures."""
        return self.drugs > 0 and self.failed_pages == 0 and self.failed_details == 0


class IncompleteScrapeError(RuntimeError):
    """A scrape finished with missing pages, failed details or no records."""

    def __init__(self, summary: ScrapeSummary, output: Path) -> None:
        self.summary = summary
        self.output = output
        super().__init__(
            f"Scrape {summary.scrape_run_id} is incomplete "
            f"({summary.drugs} drugs, {summary.failed_pages} failed pages, "
            f"{summary.failed_details} failed details). "
            f"Collected records were saved to {output.resolve()}"
        )


def _save_records(
    records: list[dict],
    staging_file: TextIO,
    seen_urls: set[str],
    summary: ScrapeSummary,
) -> None:
    """Write each unique drug once and update the export counts."""
    for record in records:
        detail_url = record["details_url"]
        if detail_url in seen_urls:
            continue

        exported_record = record.copy()
        exported_record.pop("details_url")
        exported_record["scrape_run_id"] = summary.scrape_run_id
        exported_record["scraped_at"] = summary.scraped_at
        staging_file.write(json.dumps(exported_record, ensure_ascii=False) + "\n")
        seen_urls.add(detail_url)
        summary.drugs += 1
        summary.failed_details += record.get("detail_status") != "ok"
        summary.max_manufacturers = max(
            summary.max_manufacturers, len(record.get("_manufacturers", []))
        )
    staging_file.flush()


def _log_progress(done: int, total: int, seconds: float, summary: ScrapeSummary) -> None:
    rate = done / seconds if seconds > 0 else 0
    eta = f"{(total - done) / rate:.0f}s" if rate else "unknown"
    print(
        f"SFDA progress | {done}/{total} pages ({100 * done / total:.1f}%)"
        f" | rows {summary.drugs} | {rate:.1f} pages/s"
        f" | elapsed {seconds:.0f}s | fetch ETA {eta}"
        f" | failed pages {summary.failed_pages}, details {summary.failed_details}",
        flush=True,
    )


async def _collect_pages(
    client: httpx.AsyncClient,
    semaphore: asyncio.Semaphore,
    pages: range,
    concurrency: int,
    staging_file: TextIO,
    summary: ScrapeSummary,
    first_page_html: str | None = None,
) -> None:
    """Keep a bounded set of page tasks active until the range is complete."""
    page_numbers = iter(pages)
    pending = set()
    seen_urls = set()
    interactive = console.is_terminal
    started = monotonic()
    next_report = started + 15
    done = 0
    if not interactive:
        print(f"SFDA fetching {len(pages)} pages | run {summary.scrape_run_id}", flush=True)

    def schedule_next_page() -> None:
        page = next(page_numbers, None)
        if page is not None:
            pending.add(asyncio.create_task(scrape_page(
                client, semaphore, page,
                initial_html=first_page_html if page == 0 else None,
            )))

    for _ in range(min(len(pages), concurrency, 16)):
        schedule_next_page()

    try:
        with Progress(
            TextColumn("[cyan]{task.description}"),
            BarColumn(),
            TextColumn("{task.completed}/{task.total} pages"),
            TimeElapsedColumn(),
            TimeRemainingColumn(),
            console=console,
            disable=not interactive,
        ) as progress:
            progress_task = progress.add_task("Scraping drug list...", total=len(pages))
            while pending:
                completed, pending = await asyncio.wait(
                    pending, return_when=asyncio.FIRST_COMPLETED,
                    timeout=None if interactive else max(0, next_report - monotonic()),
                )
                for task in completed:
                    try:
                        _, records = task.result()
                    except Exception as error:
                        summary.failed_pages += 1
                        console.print(f"[red]Page failed: {error}[/red]")
                    else:
                        _save_records(records, staging_file, seen_urls, summary)
                    progress.advance(progress_task)
                    done += 1
                    schedule_next_page()
                now = monotonic()
                if not interactive and (now >= next_report or not pending):
                    _log_progress(done, len(pages), now - started, summary)
                    next_report = now + 15
    finally:
        # Finish cancellation before the HTTP client and staging file close.
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)


def _print_summary(summary: ScrapeSummary, output: Path) -> None:
    color = "green" if summary.is_complete else "red"
    console.print(
        Panel(
            f"Run ID: {summary.scrape_run_id}\n"
            f"Collection started: {summary.scraped_at}\n"
            f"[{color}]Drugs: {summary.drugs}[/{color}]\n"
            f"Details successful: {summary.drugs - summary.failed_details}\n"
            f"Details failed: {summary.failed_details}\n"
            f"Failed pages: {summary.failed_pages}\n"
            f"Manufacturer pairs: {summary.max_manufacturers}\n"
            f"CSV columns: {len(csv_fields(summary.max_manufacturers))}\n"
            f"New manufacturers: {summary.new_manufacturers}\n"
            f"New drug descriptions: {summary.new_drugs}\n"
            f"New manufacturer links: {summary.new_links}\n"
            f"Manufacturer dimension: {output.parent / 'dim_manufacturer.csv'}\n"
            f"Output: {output.resolve()}",
            title="Scraping Complete" if summary.is_complete else "Scraping Incomplete",
            border_style=color,
        )
    )


async def scrape(
    start: int, end: int | None, concurrency: int, output: Path
) -> ScrapeSummary:
    """Scrape an inclusive range, saving collected records before reporting failure.

    Raise IncompleteScrapeError if pages or details failed or no drugs were found.
    Network, file and dimension-update errors also propagate to the caller.
    """
    if start < 0:
        raise ValueError("Start page must be non-negative")
    if concurrency < 1:
        raise ValueError("Concurrency must be at least 1")
    if end is not None and end < start:
        raise ValueError("End page cannot be before start page")

    summary = ScrapeSummary(is_full_scrape=start == 0 and end is None)
    output.parent.mkdir(parents=True, exist_ok=True)
    semaphore = asyncio.Semaphore(concurrency)
    limits = httpx.Limits(
        max_connections=concurrency, max_keepalive_connections=concurrency
    )
    async with httpx.AsyncClient(
        timeout=httpx.Timeout(30.0, connect=15.0),
        limits=limits,
        follow_redirects=True,
        headers={"User-Agent": "Mozilla/5.0 (compatible; SFDA-Research-Scraper/4.0)"},
    ) as client:
        first_page_html = None
        if end is None:
            if not console.is_terminal:
                print("SFDA discovering page count", flush=True)
            first_page_html = await request_html(client, semaphore, BASE_URL, {"page": 0})
            end = discover_last_page(first_page_html)
        if end < start:
            raise ValueError("End page cannot be before start page")

        staging_file = NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=output.parent,
            prefix=f"{output.name}.", suffix=".partial.jsonl", delete=False,
        )
        staging_path = Path(staging_file.name)
        try:
            with staging_file:
                await _collect_pages(
                    client, semaphore, range(start, end + 1),
                    concurrency, staging_file, summary, first_page_html,
                )
        finally:
            # Retain staging data if conversion fails so it can be recovered.
            if not console.is_terminal:
                print("SFDA writing CSV and updating dimensions", flush=True)
            export_csv(staging_path, output, summary.max_manufacturers)
            updates = update_dimensions(output)
            summary.new_manufacturers = updates.manufacturers
            summary.new_drugs = updates.drugs
            summary.new_links = updates.links
            staging_path.unlink(missing_ok=True)

    _print_summary(summary, output)
    if not summary.is_complete:
        raise IncompleteScrapeError(summary, output)
    return summary
