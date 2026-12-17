import asyncio
import random

import httpx


def _decode_response(response: httpx.Response) -> str:
    """Extract HTML insert commands from Drupal JSON or accept plain HTML."""
    if "application/json" not in response.headers.get("content-type", ""):
        return response.text

    commands = response.json()
    if not isinstance(commands, list):
        raise ValueError("Expected Drupal AJAX commands")

    fragments = [
        command["data"]
        for command in commands
        if isinstance(command, dict)
        and command.get("command") == "insert"
        and isinstance(command.get("data"), str)
    ]
    if not fragments:
        raise ValueError("AJAX response contains no content")
    return "\n".join(fragments)


async def request_html(
    client: httpx.AsyncClient,
    semaphore: asyncio.Semaphore,
    url: str,
    params: dict | None = None,
) -> str:
    """Fetch content with a shared request limit and transient-error retries."""
    # Preserve the registration ID and other query parameters on detail URLs.
    endpoint = httpx.URL(url)
    query = dict(endpoint.params)
    query.update(params or {})
    query["_wrapper_format"] = "drupal_ajax"
    for attempt in range(5):
        try:
            async with semaphore:
                response = await client.get(endpoint, params=query)
                response.raise_for_status()
                return _decode_response(response)
        except (httpx.RequestError, httpx.HTTPStatusError) as exc:
            if isinstance(exc, httpx.HTTPStatusError):
                status = exc.response.status_code
                if status not in {408, 429, 500, 502, 503, 504}:
                    raise
            if attempt == 4:
                raise
            delay = min(30, 2 ** attempt) + random.uniform(0, 0.5)
            await asyncio.sleep(delay)
    raise RuntimeError("Unreachable request failure")
