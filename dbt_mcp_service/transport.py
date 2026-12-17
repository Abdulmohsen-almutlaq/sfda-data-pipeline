"""HTTP binding, allowed origins, health checks and download routes."""

import os

from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from starlette.requests import Request
from starlette.responses import Response

from .downloads import Downloads
from .exports import check_reader
from .prompts import ANALYST_INSTRUCTIONS

PORT = 8000
HOSTS = (f"127.0.0.1:{PORT}", f"localhost:{PORT}")
DOWNLOAD_BASE = f"http://{HOSTS[0]}"


def health(request: Request) -> Response:
    check_reader()
    return Response("ok")


def create_transport(files: Downloads) -> FastMCP:
    server = FastMCP(
        "SFDA dbt",
        instructions=ANALYST_INSTRUCTIONS,
        host=os.getenv("MCP_BIND", "127.0.0.1"),
        port=PORT,
        stateless_http=True,
        json_response=True,
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=list(HOSTS),
            allowed_origins=[f"http://{host}" for host in HOSTS],
        ),
    )
    server.custom_route("/download/{token}.csv", methods=["GET"])(files.download)
    server.custom_route("/health", methods=["GET"])(health)
    return server
