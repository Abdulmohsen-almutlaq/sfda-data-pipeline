import asyncio
import csv
import io

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client


async def main():
    async with httpx.AsyncClient(
        base_url="http://127.0.0.1:8000", timeout=90
    ) as client:
        (await client.get("/health")).raise_for_status()
        async with (
            streamable_http_client("http://127.0.0.1:8000/mcp") as (
                read,
                write,
                _,
            ),
            ClientSession(read, write) as session,
        ):
            init = await session.initialize()
            assert "execute_readonly_sql" in init.instructions
            tools = await session.list_tools()
            assert {t.name for t in tools.tools} == {
                "list",
                "get_node_details_dev",
                "get_lineage_dev",
                "query_csv",
                "execute_readonly_sql",
                "rank_manufacturers",
            }
            descriptions = {t.name: t.description for t in tools.tools}
            assert "GROUP BY" in descriptions["execute_readonly_sql"]
            assert "execute_readonly_sql" in descriptions["query_csv"]
            node = "model.drug_registry.latest_drugs"
            for name, args in [
                ("list", {}),
                ("get_node_details_dev", {"node_id": node}),
                ("get_lineage_dev", {"unique_id": node}),
            ]:
                result = await session.call_tool(name, args)
                assert not result.isError and "latest_drugs" in str(result.content), (
                    result.content
                )
                print(name, "OK")
            result = await session.call_tool("query_csv", {"model": "latest_drugs"})
            assert not result.isError, result.content
            info = result.structuredContent
            response = await client.get(info["download_url"])
            response.raise_for_status()
            assert response.headers["content-type"].startswith("text/csv")
            rows = list(csv.reader(io.StringIO(response.content.decode("utf-8-sig"))))
            assert rows[0] == info["columns"]
            assert "detail_register_number" in rows[0]
            assert not {"drug_id", "scrape_run_id", "source_row_number"}.intersection(
                rows[0]
            )
            assert len(rows) == info["row_count"] + 1
            assert rows[1:6] == [[v or "" for v in row] for row in info["preview"]]
            print("CSV verified", len(rows) - 1, "rows")
            leaders = await session.call_tool("rank_manufacturers", {"top_n": 1})
            assert not leaders.isError, leaders.content
            ranking = leaders.structuredContent
            assert "manufacturer_id" not in ranking["columns"]
            assert "registrations" in ranking["columns"]
            assert "trade_names" not in ranking["columns"]
            assert ranking["inline_complete"] and ranking["row_count"] >= 1
            for row in ranking["rows"]:
                leader = dict(zip(ranking["columns"], row, strict=True))
                assert leader["position"] == 1
                assert leader["tied_at_position"] == ranking["row_count"]
                assert leader["manufacturers_evaluated"] >= ranking["row_count"]
            print("Global manufacturer ranking verified")
            bad = await session.call_tool("query_csv", {"model": "pg_roles"})
            assert bad.isError
            report = await session.call_tool(
                "execute_readonly_sql",
                {
                    "sql_query": "SELECT min(drug_id) AS drug_id, count(DISTINCT drug_id) AS total FROM latest_drugs",
                },
            )
            assert not report.isError, report.content
            assert report.structuredContent["columns"] == ["total"]
            assert report.structuredContent["rows"] == [[info["row_count"]]]


if __name__ == "__main__":
    asyncio.run(main())
