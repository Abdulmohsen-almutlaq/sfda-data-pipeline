"""In-memory downloads expire on timeout, eviction or process restart."""

import re
import secrets
from threading import Lock

from cachetools import TTLCache
from starlette.requests import Request
from starlette.responses import Response


class Downloads:
    def __init__(self, base_url: str, ttl: int = 900, capacity: int = 64 * 1024 * 1024):
        self._base_url = base_url
        self._files = TTLCache(
            maxsize=capacity, ttl=ttl, getsizeof=lambda item: len(item[0])
        )
        self._lock = Lock()

    def publish(self, data: bytes, filename: str = "sfda") -> dict[str, str | int]:
        stem = re.sub(r"(?i)\.csv$", "", filename.strip())
        stem = re.sub(r"[^a-zA-Z0-9_-]+", "_", stem)[:100].strip("_-")
        filename = (stem or "sfda") + ".csv"
        token = secrets.token_urlsafe(32)
        with self._lock:
            self._files[token] = (data, filename)
        return {
            "filename": filename,
            "download_url": f"{self._base_url}/download/{token}.csv",
            "expires_in_seconds": self._files.ttl,
        }

    async def download(self, request: Request) -> Response:
        with self._lock:
            item = self._files.get(request.path_params["token"])
        if item is None:
            return Response(status_code=404)
        data, filename = item
        return Response(
            data,
            media_type="text/csv",
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
            },
        )
