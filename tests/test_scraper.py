"""Offline checks for parsing, request counts and pagination reuse."""

import asyncio
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
from rich.console import Console

from drug_registry.api.client import request_html
from drug_registry.api.pages import enrich_drug, scrape_page
from drug_registry.parsers.drugs import parse_details, parse_page
from drug_registry.pipeline import scrape

LIST_HTML = """
<html><nav><table><tbody><tr><td>Unrelated</td></tr></tbody></table></nav>
<table class="table table-striped"><tbody><tr>
<td>Ingredient</td><td>Example</td><td>10</td><td>Tablet</td><td>20</td>
<td><a href="/en/details_data?nid=1&amp;id=001234&amp;page=0">Details</a></td>
</tr></tbody></table><a href="?page=0">Last</a></html>
"""

DETAIL_HTML = """
<html><header><table><tbody><tr><th>Price</th><td>Wrong</td></tr></tbody></table></header>
<table><tbody class="attachmentstr extra-class">
<tr><th>Trade Name</th><td><span>Example</span></td></tr>
<tr><th>Register Number</th><td>001234</td></tr>
<tr><th>Price</th><td>25</td></tr>
<tr><th>Manufacturers</th><td>Name : Maker A | Country : Saudi Arabia<br>
Name : Maker B | Country : Germany</td></tr>
</tbody></table></html>
"""


class ParserTests(unittest.TestCase):
    def test_list_parser_ignores_surrounding_tables(self):
        records = parse_page(LIST_HTML)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["trade_name"], "Example")
        self.assertEqual(
            records[0]["details_url"],
            "https://www.sfda.gov.sa/en/details_data?nid=1&id=001234&page=0",
        )

    def test_detail_parser_preserves_fields_and_manufacturers(self):
        fields, manufacturers = parse_details(DETAIL_HTML)
        self.assertEqual(fields, {
            "trade_name": "Example", "detail_register_number": "001234", "price": "25",
        })
        self.assertEqual(manufacturers, [("Maker A", "Saudi Arabia"), ("Maker B", "Germany")])

    def test_missing_tables_still_fail(self):
        for parser in (parse_page, parse_details):
            with self.subTest(parser=parser.__name__), self.assertRaises(ValueError):
                parser("<html><p>No drug data</p></html>")


class RequestTests(unittest.IsolatedAsyncioTestCase):
    async def test_ajax_keeps_registration_query_parameters(self):
        def respond(request):
            self.assertEqual(request.url.params["id"], "001234")
            self.assertEqual(request.url.params["nid"], "1")
            self.assertEqual(request.url.params["page"], "0")
            self.assertEqual(request.url.params["_wrapper_format"], "drupal_ajax")
            return httpx.Response(200, json=[{"command": "insert", "data": DETAIL_HTML}])

        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            html = await request_html(
                client, asyncio.Semaphore(1), parse_page(LIST_HTML)[0]["details_url"]
            )
        self.assertEqual(parse_details(html)[0]["price"], "25")

    async def test_http_failures_do_not_repeat_the_retry_budget(self):
        for status, expected_calls in ((404, 1), (503, 5)):
            with self.subTest(status=status):
                calls = []

                def respond(request):
                    calls.append(request.url)
                    return httpx.Response(status)

                async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
                    with patch("asyncio.sleep", new_callable=AsyncMock):
                        record = await enrich_drug(
                            client, asyncio.Semaphore(2), parse_page(LIST_HTML)[0]
                        )
                self.assertEqual(len(calls), expected_calls)
                self.assertTrue(record["detail_status"].startswith("failed:"))

    async def test_invalid_detail_html_can_be_retried(self):
        calls = []

        def respond(request):
            calls.append(request.url)
            return httpx.Response(200, text="<p>Incomplete</p>" if len(calls) == 1 else DETAIL_HTML)

        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            with patch("asyncio.sleep", new_callable=AsyncMock):
                record = await enrich_drug(client, asyncio.Semaphore(2), parse_page(LIST_HTML)[0])
        self.assertEqual(len(calls), 2)
        self.assertEqual(record["detail_status"], "ok")

    async def test_cached_list_html_needs_only_detail_requests(self):
        calls = []

        def respond(request):
            calls.append(request.url.path)
            return httpx.Response(200, text=DETAIL_HTML)

        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            _, records = await scrape_page(
                client, asyncio.Semaphore(2), 0, initial_html=LIST_HTML
            )
        self.assertEqual(calls, ["/en/details_data"])
        self.assertEqual(records[0]["detail_status"], "ok")

    async def test_invalid_cached_list_html_is_refetched(self):
        calls = []

        def respond(request):
            calls.append(request.url.path)
            html = LIST_HTML if request.url.path == "/en/drugs-list" else DETAIL_HTML
            return httpx.Response(200, text=html)

        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            with patch("asyncio.sleep", new_callable=AsyncMock):
                _, records = await scrape_page(
                    client, asyncio.Semaphore(2), 0, initial_html="<p>Incomplete</p>"
                )
        self.assertEqual(calls, ["/en/drugs-list", "/en/details_data"])
        self.assertEqual(records[0]["detail_status"], "ok")

    async def test_auto_pagination_fetches_page_zero_once(self):
        calls = []

        def respond(request):
            calls.append(request.url.path)
            html = LIST_HTML if request.url.path == "/en/drugs-list" else DETAIL_HTML
            return httpx.Response(200, text=html)

        client = httpx.AsyncClient(transport=httpx.MockTransport(respond))
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "drugs.csv"
            with patch("drug_registry.pipeline.httpx.AsyncClient", return_value=client):
                with patch("drug_registry.pipeline.console", Console(file=io.StringIO())), patch(
                    "sys.stdout", new_callable=io.StringIO
                ) as log:
                    summary = await scrape(0, None, 2, output)
                self.assertIn("1/1 pages (100.0%) | rows 1", log.getvalue())
                self.assertIn("fetch ETA 0s", log.getvalue())
            self.assertTrue(output.is_file())
            self.assertTrue((output.parent / "dim_drug.csv").is_file())
        self.assertEqual(calls, ["/en/drugs-list", "/en/details_data"])
        self.assertTrue(summary.is_complete)
        self.assertTrue(summary.is_full_scrape)

    async def test_custom_range_is_not_a_confirmed_full_scrape(self):
        def respond(request):
            html = LIST_HTML if request.url.path == "/en/drugs-list" else DETAIL_HTML
            return httpx.Response(200, text=html)

        client = httpx.AsyncClient(transport=httpx.MockTransport(respond))
        with tempfile.TemporaryDirectory() as folder:
            with patch("drug_registry.pipeline.httpx.AsyncClient", return_value=client):
                with patch("drug_registry.pipeline.console", Console(file=io.StringIO())):
                    summary = await scrape(0, 0, 2, Path(folder) / "drugs.csv")
        self.assertFalse(summary.is_full_scrape)


if __name__ == "__main__":
    unittest.main()
