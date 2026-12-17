"""Offline regression checks for archive safety and dimension file integrity."""

import csv
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from drug_registry.exports.dimensions.drugs import update_dimensions
from drug_registry.exports.dimensions.manufacturers import (
    manufacturer_pairs,
    read_manufacturer_dimension,
)
from drug_registry.exports.files.archive import (
    archive_successful_run,
    load_archived_run,
)
from drug_registry.exports.files.safe_write import file_lock, write_table
from drug_registry.pipeline import ScrapeSummary
from drug_registry.schema import csv_fields


class ExportTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def test_nested_lock_cannot_release_its_owner(self):
        path = self.folder / "dimensions.lock"
        with file_lock(path, "Busy"):
            with self.assertRaisesRegex(RuntimeError, "Busy"):
                with file_lock(path, "Busy"):
                    self.fail("Second writer acquired the same lock")
            self.assertTrue(path.exists())
        self.assertFalse(path.exists())

    def test_failed_write_keeps_previous_csv_and_releases_lock(self):
        path = self.folder / "dimension.csv"
        path.write_bytes(b"original")
        with self.assertRaises(ValueError):
            with file_lock(self.folder / "dimension.lock", "Busy"):
                write_table(path, ["id"], [{"id": 1}, {"unexpected": 2}])
        self.assertEqual(path.read_bytes(), b"original")
        self.assertEqual(list(self.folder.iterdir()), [path])

    def source(self, extra_columns=(), count=1, name="Example"):
        summary = ScrapeSummary(drugs=count, is_full_scrape=True)
        columns = [*csv_fields(1), *extra_columns]
        row = dict.fromkeys(columns, "null")
        row.update(
            scrape_run_id=summary.scrape_run_id,
            scraped_at=summary.scraped_at,
            detail_status="ok", trade_name=name,
            Manufacturer_name="Maker", Manufacturer_country="Saudi Arabia",
        )
        path = self.folder / "source.csv"
        with path.open("w", encoding="utf-8-sig", newline="") as destination:
            writer = csv.DictWriter(destination, fieldnames=columns)
            writer.writeheader()
            writer.writerows(row for _ in range(count))
        return path, summary

    def test_large_archive_round_trip_uses_bounded_file_hashing(self):
        path, summary = self.source(count=200, name="x" * 6000)
        expected_hash = hashlib.sha256(path.read_bytes()).hexdigest()
        with patch.object(Path, "read_bytes", side_effect=AssertionError("Unbounded read")):
            archived = archive_successful_run(path, summary)
            run = load_archived_run(archived)
        self.assertEqual(run.receipt["sha256"], expected_hash)
        self.assertEqual(len(run.rows), summary.drugs)
        self.assertEqual(run.run_id, summary.scrape_run_id)
        self.assertTrue(run.receipt["is_full_scrape"])

    def test_archive_rejects_unsafe_run_ids_before_creating_directories(self):
        path, summary = self.source()
        for run_id in ("../escaped", str(self.folder / "escaped"), "sfda_bad", None):
            with self.subTest(run_id=run_id):
                summary.scrape_run_id = run_id
                with self.assertRaisesRegex(ValueError, "run ID"):
                    archive_successful_run(path, summary)
        self.assertFalse((self.folder / "runs").exists())
        self.assertFalse((self.folder / "escaped").exists())

    def test_tampered_archive_is_rejected(self):
        path, summary = self.source()
        archived = archive_successful_run(path, summary)
        with archived.open("a", encoding="utf-8") as destination:
            destination.write("tampered")
        with self.assertRaisesRegex(ValueError, "no longer matches"):
            load_archived_run(archived)

    def test_reserved_upload_columns_are_rejected(self):
        for column in ("source_row_number", "source_row_hash"):
            with self.subTest(column=column):
                path, summary = self.source(extra_columns=(column,))
                archived = archive_successful_run(path, summary)
                with self.assertRaisesRegex(ValueError, "reserved"):
                    load_archived_run(archived)

    def test_legacy_receipt_without_scope_remains_supported(self):
        path, summary = self.source()
        archived = archive_successful_run(path, summary)
        receipt_path = archived.parent / "success.json"
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        receipt.pop("is_full_scrape")
        receipt_path.write_text(json.dumps(receipt), encoding="utf-8")
        self.assertIsNone(load_archived_run(archived).receipt.get("is_full_scrape"))

    def test_malformed_dimensions_are_rejected_without_rewriting_them(self):
        path, _ = self.source()
        update_dimensions(path)
        for filename in ("dim_drug.csv", "bridge_drug_manufacturer.csv"):
            dimension = self.folder / filename
            original = dimension.read_bytes()
            for malformed in (b"1\n", b"1,2,3\n"):
                with self.subTest(filename=filename, malformed=malformed):
                    corrupted = original + malformed
                    dimension.write_bytes(corrupted)
                    with self.assertRaisesRegex(ValueError, "Malformed row"):
                        update_dimensions(path)
                    self.assertEqual(dimension.read_bytes(), corrupted)
                    self.assertFalse((self.folder / "dimensions.lock").exists())
            dimension.write_bytes(original)

    def test_duplicate_manufacturer_headers_are_rejected(self):
        path = self.folder / "manufacturers.csv"
        path.write_text(
            "manufacturer_id,manufacturer_name,manufacturer_country,manufacturer_id\n"
            "1,Maker,Saudi Arabia,2\n", encoding="utf-8",
        )
        with self.assertRaisesRegex(ValueError, "columns"):
            read_manufacturer_dimension(path)

    def test_malformed_manufacturer_rows_are_rejected(self):
        path = self.folder / "manufacturers.csv"
        for row in ("1,Maker", "1,Maker,Saudi Arabia,extra"):
            with self.subTest(row=row):
                path.write_text(
                    "manufacturer_id,manufacturer_name,manufacturer_country\n" + row + "\n",
                    encoding="utf-8",
                )
                with self.assertRaisesRegex(ValueError, "Malformed row"):
                    read_manufacturer_dimension(path)

    def test_missing_manufacturer_fields_raise_clear_errors(self):
        for row in (
            {"Manufacturer_name": "Maker"},
            {"Manufacturer_name": "Maker", "Manufacturer_country": None},
            {None: ["extra"]},
        ):
            with self.subTest(row=row), self.assertRaises(ValueError):
                manufacturer_pairs(row)

    def test_manufacturer_slots_are_trimmed_and_deduplicated(self):
        self.assertEqual(manufacturer_pairs({
            "Manufacturer_name": " Maker ", "Manufacturer_country": " Saudi Arabia ",
            "Manufacturer_2_name": "Maker", "Manufacturer_2_country": "Saudi Arabia",
            "Manufacturer_3_name": "Other", "Manufacturer_3_country": "",
            "Manufacturer_4_name": "null", "Manufacturer_4_country": "Germany",
        }), {("Maker", "Saudi Arabia"), ("Other", "null")})

    def test_repeated_dimension_updates_preserve_ids_and_links(self):
        path, _ = self.source()
        first = update_dimensions(path)
        saved = {name: (self.folder / name).read_bytes() for name in (
            "dim_drug.csv", "dim_manufacturer.csv", "bridge_drug_manufacturer.csv",
        )}
        second = update_dimensions(path)
        self.assertEqual((first.drugs, first.manufacturers, first.links), (1, 1, 1))
        self.assertEqual((second.drugs, second.manufacturers, second.links), (0, 0, 0))
        for name, content in saved.items():
            self.assertEqual((self.folder / name).read_bytes(), content)


if __name__ == "__main__":
    unittest.main()
