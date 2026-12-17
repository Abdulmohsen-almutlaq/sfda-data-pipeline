"""Temporary ChatGPT test gateway. Only forward MCP POSTs and signed CSV links."""

import asyncio
import hashlib
import hmac
import os
import re
import secrets
import signal
import time
from contextlib import asynccontextmanager

import httpx
import uvicorn
from starlette.applications import Starlette
from starlette.responses import Response
from starlette.routing import Route

BASE = os.environ["PUBLIC_BASE"]
KEY = os.environ["TEST_KEY"]
UPSTREAM = "http://dbt-mcp:8000"
TOKEN = re.compile(rb"http://127\.0\.0\.1:8000/download/([A-Za-z0-9_-]{43})\.csv")
PRIVATE = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}
END = time.monotonic() + (float(os.environ["EXPIRES_AT"]) - time.time())


def signature(token):
    return hmac.new(KEY.encode(), token.encode(), hashlib.sha256).hexdigest()


def public_link(match):
    token = match[1].decode()
    return f"{BASE}/csv/{signature(token)}/{token}.csv".encode()


async def mcp(request):
    if time.monotonic() >= END or not secrets.compare_digest(
        request.path_params["key"].encode(), KEY.encode()
    ):
        return Response(status_code=404)
    if request.headers.get("origin") not in (None, "https://chatgpt.com"):
        return Response(status_code=403)
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > 65536:
            return Response(status_code=413)
        body.extend(chunk)
    headers = {
        "host": "127.0.0.1:8000",
        "content-type": "application/json",
        "accept": "application/json, text/event-stream",
    }
    if "mcp-protocol-version" in request.headers:
        headers["mcp-protocol-version"] = request.headers["mcp-protocol-version"]
    async with httpx.AsyncClient(timeout=90) as client:
        result = await client.post(
            UPSTREAM + "/mcp", headers=headers, content=bytes(body)
        )
    return Response(
        TOKEN.sub(public_link, result.content),
        result.status_code,
        headers=PRIVATE,
        media_type=result.headers.get("content-type"),
    )


async def download(request):
    token = request.path_params["token"]
    if (
        time.monotonic() >= END
        or not re.fullmatch("[A-Za-z0-9_-]{43}", token)
        or not secrets.compare_digest(
            request.path_params["sig"].encode(), signature(token).encode()
        )
    ):
        return Response(status_code=404)
    async with httpx.AsyncClient(timeout=30) as client:
        result = await client.get(f"{UPSTREAM}/download/{token}.csv")
    if result.status_code != 200:
        return Response(status_code=404)
    return Response(
        result.content,
        media_type="text/csv",
        headers={
            **PRIVATE,
            "Content-Disposition": result.headers["content-disposition"],
            "X-Content-Type-Options": "nosniff",
        },
    )


@asynccontextmanager
async def lifetime(app):
    timer = asyncio.get_running_loop().call_later(
        max(0, END - time.monotonic()), os.kill, os.getpid(), signal.SIGTERM
    )
    try:
        yield
    finally:
        timer.cancel()


app = Starlette(
    lifespan=lifetime,
    routes=[
        Route("/{key}/mcp", mcp, methods=["POST"]),
        Route("/csv/{sig}/{token}.csv", download, methods=["GET"]),
    ],
)
uvicorn.run(app, host="0.0.0.0", port=8100, access_log=False)
