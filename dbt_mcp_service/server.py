"""Start the local SFDA dbt MCP server."""

import asyncio

import uvicorn
from mcp.server.fastmcp import FastMCP

from .dbt_setup import setup_dbt
from .downloads import Downloads
from .tools import register_csv_tools
from .transport import DOWNLOAD_BASE, create_transport


async def create_server() -> FastMCP:
    files = Downloads(DOWNLOAD_BASE)
    server = create_transport(files)
    native_show = setup_dbt(server)
    register_csv_tools(server, native_show, files.publish)
    return server


if __name__ == "__main__":
    service = asyncio.run(create_server())
    uvicorn.run(
        service.streamable_http_app(),
        host=service.settings.host,
        port=service.settings.port,
        access_log=False,
    )
