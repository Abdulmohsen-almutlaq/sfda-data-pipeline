"""Collect scrape options and run the interactive workflow."""

import asyncio
from dataclasses import dataclass
from pathlib import Path

import questionary
from rich.panel import Panel

from ..exports.files.archive import archive_successful_run
from ..exports.postgres.bronze import upload_completed_run
from ..exports.postgres.dimensions import import_dimensions
from ..pipeline import scrape
from .console import console


@dataclass(frozen=True)
class ScrapeOptions:
    start: int
    end: int | None
    concurrency: int
    output: Path


def _prompt_page_range() -> tuple[int, int | None] | None:
    mode = questionary.select(
        "Scraping mode:", choices=["All pages", "Custom range"]
    ).ask()
    if mode is None:
        return None
    if mode == "All pages":
        return 0, None

    start_answer = questionary.text(
        "Start page:", default="0",
        validate=lambda value: value.isdigit() or "Enter a non-negative integer",
    ).ask()
    if start_answer is None:
        return None
    end_answer = questionary.text(
        "End page:", default="10",
        validate=lambda value: value.isdigit() or "Enter a non-negative integer",
    ).ask()
    if end_answer is None:
        return None

    start, end = int(start_answer), int(end_answer)
    if end < start:
        raise ValueError("End page cannot be before start page")
    return start, end


def _prompt_scrape_options() -> ScrapeOptions | None:
    page_range = _prompt_page_range()
    if page_range is None:
        return None

    concurrency = questionary.select(
        "Concurrent requests:",
        choices=["3", "5", "10", "20", "30", "40", "50", "75", "100"],
        default="20",
    ).ask()
    if concurrency is None:
        return None
    filename = questionary.text(
        "Output CSV filename:", default="output/sfda_drugs.csv"
    ).ask()
    if filename is None:
        return None

    start, end = page_range
    return ScrapeOptions(start, end, int(concurrency), Path(filename).with_suffix(".csv"))


def _confirm_scrape(options: ScrapeOptions) -> bool:
    end_page = options.end if options.end is not None else "Auto"
    console.print(
        Panel(
            f"Pages: {options.start} - {end_page}\n"
            f"Concurrent requests: {options.concurrency}\n"
            f"Integrated details: Yes\n"
            f"Output: {options.output.resolve()}",
            title="Configuration",
        )
    )
    return bool(questionary.confirm("Start scraping?", default=True).ask())


def main() -> None:
    """Run the menu until the user exits or cancels configuration."""
    console.print(Panel.fit("[bold cyan]Drug Registry[/bold cyan]"))
    while questionary.select(
        "Select an action:", choices=["Start scraping", "Exit"]
    ).ask() == "Start scraping":
        try:
            options = _prompt_scrape_options()
        except ValueError as error:
            console.print(f"[red]{error}[/red]")
            continue
        if options is None:
            break
        if not _confirm_scrape(options):
            continue

        try:
            summary = asyncio.run(
                scrape(options.start, options.end, options.concurrency, options.output)
            )
            archived = archive_successful_run(options.output, summary)
            console.print(f"Successful run saved to {archived.resolve()}")
            counts = import_dimensions(options.output.parent)
            console.print(f"PostgreSQL dimensions updated: {counts}")
            result = upload_completed_run(archived)
            console.print(f"[green]Uploaded {result.rows} rows to PostgreSQL Bronze and drug_scrape_history.[/green]")
        except KeyboardInterrupt:
            console.print("[yellow]Stopped. Completed records were exported.[/yellow]")
        except Exception as error:
            console.print(f"[red]Scraping error: {error}[/red]")

        if not questionary.confirm("Return to main menu?", default=True).ask():
            break
