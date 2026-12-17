"""MCP handlers for analytical reports and raw CSV exports."""

import asyncio
from collections.abc import Callable
from pathlib import Path
from typing import Any

from dbt_mcp.tools.definitions import ToolDefinition
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

from .analysis import run_report
from .exports import MAX_ROWS, export_csv
from .prompts import FILENAME_GUIDE, RANK_DESCRIPTION, RAW_DESCRIPTION, SQL_DESCRIPTION
from .rankings import Metric, Scope, ranking_sql

Publish = Callable[[bytes, str], dict[str, str | int]]


def _sql_tool(native_show, publish: Publish):
    async def execute_readonly_sql(
        sql_query: str,
        limit: int = MAX_ROWS,
        filename: str = "sfda_report",
        include_internal_ids: bool = False,
    ) -> dict[str, Any]:
        info, data = await run_report(
            native_show, sql_query, limit, include_internal_ids=include_internal_ids
        )
        return {**info, **publish(data, filename)} if data else info

    return execute_readonly_sql


def _ranking_tool(execute_sql):
    async def rank_manufacturers(
        metric: Metric = "registrations",
        scope: Scope = "global",
        top_n: int = 10,
        filename: str = "",
        include_internal_ids: bool = False,
    ) -> dict[str, Any]:
        query = ranking_sql(metric, scope, top_n)
        return await execute_sql(
            query,
            filename=filename or f"{scope}_manufacturers_by_{metric}",
            include_internal_ids=include_internal_ids,
        )

    return rank_manufacturers


def _csv_tool(export, publish: Publish, rank, execute_sql):
    slots = asyncio.Semaphore(4)

    async def query_csv(
        model: str,
        columns: list[str] | None = None,
        filters: dict[str, str] | None = None,
        filename: str = "",
        include_internal_ids: bool = False,
    ) -> dict[str, Any]:
        # Older ChatGPT connections only know query_csv(model, columns, filters).
        if model == "localization_opportunities":
            if columns or filters:
                raise ValueError(
                    "This report ranks the complete eligible population. Omit columns and filters."
                )
            sql = Path(__file__).with_name("examples") / "localization_supply.sql"
            return await execute_sql(
                sql.read_text(encoding="utf-8"),
                filename=filename or "sfda_top_30_localization_opportunities",
            )
        if model == "manufacturer_rankings":
            options = filters or {}
            if columns or options.keys() - {"scope", "metric", "top_n"}:
                raise ValueError(
                    "Omit columns and use only scope, metric and top_n for rankings."
                )
            return await rank(
                scope=options.get("scope", "global"),
                metric=options.get("metric", "registrations"),
                top_n=int(options.get("top_n", "10")),
                filename=filename,
                include_internal_ids=include_internal_ids,
            )
        async with slots:
            result = await asyncio.to_thread(
                export,
                model,
                columns,
                filters,
                include_internal_ids=include_internal_ids,
            )
        subject = (filters or {}).get("manufacturer_name", "").strip()
        raw_name = f"raw_{model}" + (f"_{subject.lower()}" if subject else "")
        report = {
            "analysis_tools": (
                "Use execute_readonly_sql for custom joins, calculations and rankings. "
                "If it is missing, refresh the SFDA connection. For the top 30 localization "
                "screening report call query_csv with model=localization_opportunities "
                "and no filters or columns. Use its inline rows directly."
            ),
            "columns": result.columns,
            "preview": result.preview,
            "row_count": result.row_count,
            **publish(result.data, filename or raw_name),
        }
        if model == "manufacturer_portfolio":
            report["report_type"] = (
                "Raw product relationships, not a manufacturer ranking"
            )
            report["ranking_example"] = {
                "model": "manufacturer_rankings",
                "filters": {
                    "scope": "saudi_vs_foreign",
                    "metric": "products",
                    "top_n": "1",
                },
            }
            report["guidance"] = (
                "For leaders, use rank_manufacturers or call query_csv with the example "
                "arguments in ranking_example, omitting columns. Share the resulting ranking CSV. "
                "Choose global for a single worldwide ranking within the registry."
            )
        return report

    return query_csv


def register_csv_tools(
    server: FastMCP, native_show: ToolDefinition, publish: Publish
) -> None:
    sql_title = "Analyze SFDA data with read-only SQL"
    execute_sql = _sql_tool(native_show.fn, publish)
    rank = _ranking_tool(execute_sql)
    server.add_tool(
        rank,
        title="Rank all SFDA manufacturers and verify ties",
        description=RANK_DESCRIPTION + FILENAME_GUIDE,
        annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False),
    )
    server.add_tool(
        execute_sql,
        title=sql_title,
        description=SQL_DESCRIPTION + FILENAME_GUIDE,
        annotations=native_show.annotations.model_copy(update={"title": sql_title}),
    )
    server.add_tool(
        _csv_tool(export_csv, publish, rank, execute_sql),
        title="Download raw SFDA records",
        description=RAW_DESCRIPTION + FILENAME_GUIDE,
        annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False),
    )
