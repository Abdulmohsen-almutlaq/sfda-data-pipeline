import asyncio

import httpx

from ..parsers.drugs import parse_details, parse_page
from ..schema import BASE_URL
from .client import request_html


async def enrich_drug(
    client: httpx.AsyncClient,
    semaphore: asyncio.Semaphore,
    record: dict,
) -> dict:
    for attempt in range(3):
        try:
            html = await request_html(client, semaphore, record["details_url"])
            fields, manufacturers = parse_details(html)
            record.update(fields)
            record["_manufacturers"] = manufacturers
            record["detail_status"] = "ok"
            return record
        except (httpx.RequestError, httpx.HTTPStatusError, ValueError) as exc:
            # HTTP failures have already exhausted request_html's retry policy.
            if isinstance(exc, (httpx.RequestError, httpx.HTTPStatusError)) or attempt == 2:
                record["_manufacturers"] = []
                record["detail_status"] = f"failed: {str(exc)[:140]}"
                return record
            await asyncio.sleep(1 + attempt)
    return record


async def scrape_page(
    client: httpx.AsyncClient,
    semaphore: asyncio.Semaphore,
    page: int,
    *,
    initial_html: str | None = None,
) -> tuple[int, list[dict]]:
    """Fetch a list page and populate details for all of its drug records."""
    for attempt in range(3):
        try:
            if attempt == 0 and initial_html is not None:
                html = initial_html
            else:
                html = await request_html(client, semaphore, BASE_URL, {"page": page})
            records = parse_page(html)
            break
        except ValueError:
            if attempt == 2:
                raise
            await asyncio.sleep(1 + attempt)

    if records:
        await asyncio.gather(*(enrich_drug(client, semaphore, record) for record in records))
    return page, records
