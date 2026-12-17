import csv
import io
import json
import unittest
from unittest.mock import AsyncMock

from dbt_mcp_service.analysis import format_report, run_report
from dbt_mcp_service.guard import compile_select


class ReportTests(unittest.IsolatedAsyncioTestCase):
    def test_ids_hidden_in_report_and_csv_unless_requested(self):
        row = {"drug_id": 42, "manufacturer_id": 7, "product_count": 10}
        output = json.dumps({"show": [{"report_row": json.dumps(row)}]})
        info, data = format_report(output, 10)
        self.assertEqual(info["rows"], [[10]])
        self.assertEqual(data.decode("utf-8-sig").splitlines(), ["product_count", "10"])
        info, data = format_report(output, 10, include_internal_ids=True)
        self.assertEqual(info["columns"], list(row))
        self.assertIn(b"42,7,10", data)

    async def test_forbidden_input_never_reaches_dbt(self):
        show = AsyncMock()
        for query in [
            "DELETE FROM latest_drugs",
            "SELECT * FROM latest_drugs; SELECT 1",
            "WITH x AS (DELETE FROM latest_drugs RETURNING *) SELECT * FROM x",
            "SELECT * INTO copied FROM latest_drugs",
            "SELECT * FROM latest_drugs FOR UPDATE",
            "SELECT * FROM pg_catalog.pg_tables",
            "SELECT * FROM public.latest_drugs",
            "SELECT * FROM latest_drugs, pg_roles",
            "SELECT current_setting('application_name') FROM latest_drugs",
            "SELECT '{{ env_var(1) }}' FROM latest_drugs",
            "SELECT * FROM latest_drugs WHERE drug_id::regclass IS NULL",
        ]:
            with self.subTest(query=query), self.assertRaises(ValueError):
                await run_report(show, query, 30)
        show.assert_not_awaited()

    def test_join_and_cte(self):
        compiled = compile_select("""
            WITH d AS (SELECT drug_id FROM {{ ref('latest_drugs') }})
            SELECT manufacturer_country, count(DISTINCT d.drug_id)
            FROM d JOIN analytics.manufacturer_portfolio m USING (drug_id)
            GROUP BY manufacturer_country ORDER BY 2 DESC LIMIT 30
        """)
        self.assertEqual(compiled.count("{{ ref("), 2)
        self.assertIn("LIMIT 30", compiled)

    async def test_one_call_generates_matching_answers(self):
        rows = [
            {"report_row": json.dumps({"n": n, "label": "a,b", "code": "001"})}
            for n in range(31)
        ]
        show = AsyncMock(return_value=json.dumps({"show": rows}))
        info, data = await run_report(show, "SELECT * FROM latest_drugs", 30)
        show.assert_awaited_once()
        self.assertTrue(info["limit_reached"])
        self.assertEqual(info["row_count"], 30)
        self.assertEqual(info["rows"][-1], [29, "a,b", "001"])
        self.assertEqual(
            list(csv.reader(io.StringIO(data.decode("utf-8-sig"))))[-1],
            ["29", "a,b", "001"],
        )

    async def test_inline_limit_keeps_complete_csv(self):
        rows = [{"report_row": json.dumps({"n": n})} for n in range(101)]
        info, data = await run_report(
            AsyncMock(return_value=json.dumps({"show": rows})),
            "SELECT drug_id FROM latest_drugs",
            20000,
        )
        self.assertEqual(len(info["rows"]), 100)
        self.assertFalse(info["inline_complete"])
        self.assertEqual(len(data.splitlines()), 102)
