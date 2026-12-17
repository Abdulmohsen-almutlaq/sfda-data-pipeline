import unittest
from typing import get_args
from unittest.mock import AsyncMock, Mock

from dbt_mcp_service.exports import Export
from dbt_mcp_service.guard import compile_select
from dbt_mcp_service.rankings import Metric, Scope, ranking_sql
from dbt_mcp_service.tools import _csv_tool


class LegacyRankingTests(unittest.IsolatedAsyncioTestCase):
    async def test_raw_extract_points_to_full_comparison(self):
        export = Mock(return_value=Export(b"csv", ["trade_name"], [["a"]], 1))
        rank = AsyncMock(return_value={"row_count": 2})
        query = _csv_tool(
            export, lambda data, name: {"filename": name}, rank, AsyncMock()
        )
        raw = await query(
            "manufacturer_portfolio", filters={"manufacturer_name": "Tabuk"}
        )
        self.assertEqual(raw["filename"], "raw_manufacturer_portfolio_tabuk")
        report = await query(**raw["ranking_example"])
        self.assertEqual(report["row_count"], 2)
        export.assert_called_once()
        rank.assert_awaited_once_with(
            scope="saudi_vs_foreign",
            metric="products",
            top_n=1,
            filename="",
            include_internal_ids=False,
        )

    async def test_unsupported_rank_filter_is_not_silently_ignored(self):
        query = _csv_tool(Mock(), Mock(), AsyncMock(), AsyncMock())
        with self.assertRaises(ValueError):
            await query("manufacturer_rankings", filters={"manufacturer_name": "Tabuk"})

    async def test_localization_uses_guarded_sql_without_partial_filters(self):
        execute = AsyncMock(return_value={"row_count": 30})
        query = _csv_tool(Mock(), Mock(), AsyncMock(), execute)
        with self.assertRaises(ValueError):
            await query(
                "localization_opportunities", filters={"country": "Saudi Arabia"}
            )
        await query("localization_opportunities")
        execute.assert_awaited_once()
        compiled = compile_select(execute.await_args.args[0])
        self.assertIn("LIMIT 30", compiled)


class RankingTests(unittest.TestCase):
    def test_every_ranking_passes_the_read_only_guard(self):
        for metric in get_args(Metric):
            for scope in get_args(Scope):
                with self.subTest(metric=metric, scope=scope):
                    query = compile_select(ranking_sql(metric, scope, 1))
                    self.assertIn("{{ ref('manufacturer_portfolio') }}", query)
                    self.assertIn("rank() OVER", query)
                    self.assertIn("position <= 1", query)
                    self.assertNotIn(" LIMIT ", query)

    def test_invalid_ranking_options_are_rejected(self):
        for args in [
            ("sales", "global", 1),
            ("products", "invalid", 1),
            ("products", "global", 0),
            ("products", "global", 20001),
            ("products", "global", True),
        ]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                ranking_sql(*args)
