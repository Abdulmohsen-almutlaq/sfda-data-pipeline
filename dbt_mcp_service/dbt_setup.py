"""Configure the read-only dbt CLI and register its metadata tools."""

import os
import shutil

from dbt_mcp.config.config import load_config
from dbt_mcp.dbt_cli.tools import create_dbt_cli_tool_definitions
from dbt_mcp.tools.definitions import ToolDefinition
from dbt_mcp.tools.register import register_tools
from mcp.server.fastmcp import FastMCP

from .exports import PROJECT

METADATA_TOOLS = ("get_lineage_dev", "get_node_details_dev", "list")


def _configure_dbt() -> None:
    if (
        not os.getenv("POSTGRES_PASSWORD")
        or os.getenv("POSTGRES_USER") != "sfda_csv_reader"
    ):
        raise RuntimeError("Run scripts/setup_dbt_mcp.py and use the CSV reader.")
    os.environ.update(
        DBT_PROJECT_DIR=str(PROJECT),
        DBT_QUIET="true",
        PGOPTIONS=(
            "-c default_transaction_read_only=on -c statement_timeout=15000 "
            "-c lock_timeout=3000 -c search_path=pg_catalog"
        ),
        DBT_PROFILES_DIR=str(PROJECT),
        DBT_PATH=shutil.which("dbt") or "dbt",
        DBT_SEND_ANONYMOUS_USAGE_STATS="false",
        DISABLE_REMOTE="true",
        DBT_MCP_ENABLE_TOOLS=",".join((*METADATA_TOOLS, "show")),
    )


def setup_dbt(server: FastMCP) -> ToolDefinition:
    """Register discovery tools and return native show for guarded execution."""
    _configure_dbt()
    config = load_config()
    if not config.dbt_cli_config:
        raise RuntimeError("Local dbt Core configuration required.")
    # Use the same dbt CLI lock for metadata and reports. Never expose raw Jinja.
    tools = {
        t.get_name().value: t
        for t in create_dbt_cli_tool_definitions(config.dbt_cli_config)
    }
    register_tools(
        server,
        [tools[name] for name in METADATA_TOOLS],
        disabled_tools=set(),
        enabled_tools=set(config.enable_tools),
        enabled_toolsets=config.enabled_toolsets,
        disabled_toolsets=config.disabled_toolsets,
    )
    return tools["show"]
