import csv
import io
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import urlparse

from starlette.requests import Request

from dbt_mcp_service import exports
from dbt_mcp_service.downloads import Downloads


class ExportTests(unittest.TestCase):
    def run_copy(self, data, count):
        with patch.object(exports, "_connect") as connect:
            cursor = connect.return_value.cursor.return_value.__enter__.return_value
            cursor.copy_expert.side_effect = lambda statement, out: out.write(data)
            cursor.rowcount = count
            cursor.description = [
                SimpleNamespace(name=name) for name in ("drug_id", "a", "b", "c")
            ]
            return exports.export_csv("latest_drugs")

    def test_business_columns(self):
        columns = [
            "drug_id",
            "trade_name",
            "manufacturer_id",
            "detail_register_number",
            "scrape_run_id",
            "source_row_number",
            "previous_run_id",
        ]
        self.assertEqual(
            exports.export_columns(columns, False),
            ["trade_name", "detail_register_number"],
        )
        self.assertEqual(exports.export_columns(columns, True), columns)
        with self.assertRaisesRegex(ValueError, "include_internal_ids"):
            exports.export_columns(["drug_id"], False)

    def test_preview_preserves_null_empty_unicode_and_multiline(self):
        data = 'a,b,c\n,"","\u0639,\n\u0631"\n'.encode()
        result = self.run_copy(data, 1)
        self.assertEqual(result.preview, [[None, "", "\u0639,\n\u0631"]])
        self.assertEqual(result.data, b"\xef\xbb\xbf" + data)

    def test_empty_result(self):
        result = self.run_copy(b"a,b\n", 0)
        self.assertEqual(result.columns, ["a", "b"])
        self.assertEqual(result.preview, [])

    def test_preview_is_bounded(self):
        result = self.run_copy(b"a\n" + b"x\n" * 7, 7)
        self.assertEqual(len(result.preview), 5)
        self.assertEqual(
            len(list(csv.reader(io.StringIO(result.data.decode("utf-8-sig"))))), 8
        )

    def test_limits_reject_partial_files(self):
        with patch.object(exports, "MAX_BYTES", 5), self.assertRaises(ValueError):
            self.run_copy(b"name\n", 0)
        with patch.object(exports, "MAX_ROWS", 1), self.assertRaises(ValueError):
            self.run_copy(b"a\nx\ny\n", 2)

    def test_invalid_models_and_duplicate_columns(self):
        with self.assertRaises(ValueError):
            exports.export_csv("pg_roles")
        with self.assertRaises(ValueError):
            exports.export_csv("latest_drugs", ["drug_id", "drug_id"])


class DownloadTests(unittest.IsolatedAsyncioTestCase):
    def request(self, link):
        token = urlparse(link["download_url"]).path.split("/")[-1].removesuffix(".csv")
        return Request({"type": "http", "path_params": {"token": token}})

    async def test_eviction_and_expiry(self):
        files = Downloads("http://localhost", capacity=4)
        original = self.request(files.publish(b"1234"))
        response = await files.download(original)
        self.assertEqual(response.body, b"1234")
        self.assertEqual(response.headers["cache-control"], "no-store")
        files.publish(b"5")
        self.assertEqual((await files.download(original)).status_code, 404)
        expired = Downloads("http://localhost", ttl=0)
        request = self.request(expired.publish(b"x"))
        self.assertEqual((await expired.download(request)).status_code, 404)
