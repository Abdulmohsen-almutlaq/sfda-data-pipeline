"""Integration checks using a temporary database on a real PostgreSQL server.

Set TEST_DATABASE_URL to an administrative connection with CREATEDB permission.
The configured database itself is never modified.
"""

import csv
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import psycopg
from psycopg import sql
from psycopg.conninfo import make_conninfo

from drug_registry.exports.dimensions.drugs import DRUG_FIELDS, update_dimensions
from drug_registry.exports.files.archive import archive_successful_run
from drug_registry.exports.postgres.bronze import upload_completed_run
from drug_registry.exports.postgres.dimensions import import_dimensions
from drug_registry.pipeline import ScrapeSummary
from drug_registry.schema import csv_fields


@unittest.skipUnless(os.getenv("TEST_DATABASE_URL"), "Set TEST_DATABASE_URL to run")
class PostgresUploadTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.admin_url = os.environ["TEST_DATABASE_URL"]
        cls.database = "drug_registry_test_" + uuid4().hex
        with psycopg.connect(cls.admin_url, autocommit=True) as conn:
            conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(cls.database)))
        cls.url = make_conninfo(cls.admin_url, dbname=cls.database)

    @classmethod
    def tearDownClass(cls):
        with psycopg.connect(cls.admin_url, autocommit=True) as conn:
            conn.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(cls.database)))

    def setUp(self):
        self.settings = patch.dict(os.environ, {"DATABASE_URL": self.url})
        self.settings.start()
        self.addCleanup(self.settings.stop)
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        with psycopg.connect(self.url) as conn:
            conn.execute("DROP SCHEMA IF EXISTS bronze CASCADE")
            conn.execute("DROP TABLE IF EXISTS public.drug_scrape_history, public.scrape_run")
            conn.execute("DROP TABLE IF EXISTS public.bridge_drug_manufacturer")
            conn.execute("DROP TABLE IF EXISTS public.dim_drug, public.dim_manufacturer")

    def dimension_files(self, manufacturer_id="1", trade_name="Example", drug_id="1"):
        folder = Path(self.folder.name)
        for filename, fields, rows in (
            ("dim_drug.csv", ["drug_id", *DRUG_FIELDS], [
                {**dict.fromkeys(DRUG_FIELDS, "null"), "drug_id": drug_id, "trade_name": trade_name}
            ]),
            ("dim_manufacturer.csv", ["manufacturer_id", "manufacturer_name", "manufacturer_country"], [
                {"manufacturer_id": "1", "manufacturer_name": "Maker", "manufacturer_country": "Saudi Arabia"}
            ]),
            ("bridge_drug_manufacturer.csv", ["drug_id", "manufacturer_id"], [
                {"drug_id": drug_id, "manufacturer_id": manufacturer_id}
            ]),
        ):
            with (folder / filename).open("w", encoding="utf-8-sig", newline="") as target:
                writer = csv.DictWriter(target, fieldnames=fields)
                writer.writeheader()
                writer.writerows(rows)
        return folder

    def test_dimension_import_and_retry(self):
        folder = self.dimension_files()
        expected = {"dim_drug": 1, "dim_manufacturer": 1, "bridge_drug_manufacturer": 1}
        self.assertEqual(import_dimensions(folder), expected)
        self.assertEqual(import_dimensions(folder), expected)

    def test_dimension_foreign_key_failure_rolls_back_all_tables(self):
        folder = self.dimension_files(manufacturer_id="999")
        with self.assertRaises(psycopg.errors.ForeignKeyViolation):
            import_dimensions(folder)
        with psycopg.connect(self.url) as conn:
            self.assertIsNone(conn.execute("SELECT to_regclass('public.dim_drug')").fetchone()[0])

    def test_dimension_id_reuse_is_rejected(self):
        folder = self.dimension_files()
        import_dimensions(folder)
        self.dimension_files(trade_name="Changed identity")
        with self.assertRaisesRegex(ValueError, "conflicts"):
            import_dimensions(folder)
        with psycopg.connect(self.url) as conn:
            self.assertEqual(conn.execute("SELECT trade_name FROM public.dim_drug").fetchone()[0], "Example")

    def test_invalid_dimension_ids_roll_back_schema_creation(self):
        for identifier in ("0", "-1", "9223372036854775808", "not-an-id"):
            with self.subTest(identifier=identifier):
                folder = self.dimension_files(drug_id=identifier)
                with self.assertRaisesRegex(ValueError, "ID"):
                    import_dimensions(folder)
                with psycopg.connect(self.url) as conn:
                    self.assertIsNone(conn.execute(
                        "SELECT to_regclass('public.dim_drug')"
                    ).fetchone()[0])

    def test_duplicate_numeric_dimension_ids_are_rejected(self):
        folder = self.dimension_files()
        path = folder / "dim_drug.csv"
        with path.open(encoding="utf-8-sig", newline="") as source:
            row = next(csv.DictReader(source))
        row["drug_id"] = "01"
        with path.open("a", encoding="utf-8", newline="") as destination:
            csv.DictWriter(destination, fieldnames=["drug_id", *DRUG_FIELDS]).writerow(row)
        with self.assertRaisesRegex(ValueError, "Duplicate ID 1"):
            import_dimensions(folder)

    def test_numeric_id_spellings_match_existing_dimensions(self):
        folder = self.dimension_files()
        import_dimensions(folder)
        self.dimension_files(drug_id="01")
        self.assertEqual(import_dimensions(folder)["dim_drug"], 1)
        self.dimension_files(drug_id="01", trade_name="Changed")
        with self.assertRaisesRegex(ValueError, "conflicts"):
            import_dimensions(folder)

    def test_partial_dimension_import_keeps_unmentioned_rows_and_links(self):
        folder = self.dimension_files()
        import_dimensions(folder)
        self.dimension_files(drug_id="2", trade_name="Second")
        expected = {"dim_drug": 2, "dim_manufacturer": 1, "bridge_drug_manufacturer": 2}
        self.assertEqual(import_dimensions(folder), expected)
        self.dimension_files()
        self.assertEqual(import_dimensions(folder), expected)
        with psycopg.connect(self.url) as conn:
            self.assertEqual(conn.execute(
                "SELECT drug_id, trade_name FROM public.dim_drug ORDER BY drug_id"
            ).fetchall(), [(1, "Example"), (2, "Second")])

    def test_empty_dimension_csvs_keep_existing_rows(self):
        folder = self.dimension_files()
        expected = import_dimensions(folder)
        for filename in ("dim_drug.csv", "dim_manufacturer.csv", "bridge_drug_manufacturer.csv"):
            path = folder / filename
            with path.open(encoding="utf-8-sig", newline="") as source:
                columns = next(csv.reader(source))
            with path.open("w", encoding="utf-8-sig", newline="") as destination:
                csv.writer(destination).writerow(columns)
        self.assertEqual(import_dimensions(folder), expected)

    def test_dimension_values_are_bound_as_data(self):
        name = "Drug'); DROP TABLE public.dim_drug CASCADE; --"
        folder = self.dimension_files(trade_name=name)
        import_dimensions(folder)
        self.assertEqual(import_dimensions(folder)["dim_drug"], 1)
        with psycopg.connect(self.url) as conn:
            self.assertEqual(conn.execute(
                "SELECT trade_name FROM public.dim_drug"
            ).fetchone()[0], name)

    def archive(
        self, names=("دواء 'test'",), manufacturers=1, price="Not priced",
        authorization_status="null", marketing_status="null",
        is_full_scrape=None,
    ):
        summary = ScrapeSummary(drugs=len(names), is_full_scrape=is_full_scrape)
        fields = csv_fields(manufacturers)
        path = Path(self.folder.name) / "source.csv"
        with path.open("w", encoding="utf-8", newline="") as target:
            writer = csv.DictWriter(target, fieldnames=fields)
            writer.writeheader()
            for name in names:
                row = dict.fromkeys(fields, "null")
                row.update(
                    scrape_run_id=summary.scrape_run_id,
                    scraped_at=summary.scraped_at,
                    detail_status="ok", trade_name=name,
                    detail_register_number="001234", price=price,
                    detail_authorization_status=authorization_status,
                    detail_marketing_status=marketing_status,
                )
                writer.writerow(row)
        update_dimensions(path)
        import_dimensions(path.parent)
        return archive_successful_run(path, summary)

    def test_full_and_partial_scope_survives_upload(self):
        for scope in (True, False):
            path = self.archive(is_full_scrape=scope)
            result = upload_completed_run(path)
            with psycopg.connect(self.url) as conn:
                stored = conn.execute(
                    "SELECT is_full_scrape FROM public.scrape_run WHERE scrape_run_id = %s",
                    (result.run_id,),
                ).fetchone()[0]
            self.assertIs(stored, scope)

    def test_legacy_archive_retry_preserves_confirmed_scope(self):
        path = self.archive()
        receipt_path = path.parent / "success.json"
        receipt = json.loads(receipt_path.read_text())
        receipt.pop("is_full_scrape")
        receipt_path.write_text(json.dumps(receipt))
        result = upload_completed_run(path)
        with psycopg.connect(self.url) as conn:
            self.assertIsNone(conn.execute("SELECT is_full_scrape FROM public.scrape_run").fetchone()[0])
            conn.execute("UPDATE public.scrape_run SET is_full_scrape = TRUE")
        self.assertEqual(upload_completed_run(path), result)
        with psycopg.connect(self.url) as conn:
            self.assertTrue(conn.execute("SELECT is_full_scrape FROM public.scrape_run").fetchone()[0])

    def test_conflicting_run_scope_is_rejected(self):
        path = self.archive(is_full_scrape=True)
        upload_completed_run(path)
        receipt_path = path.parent / "success.json"
        receipt = json.loads(receipt_path.read_text())
        receipt["is_full_scrape"] = False
        receipt_path.write_text(json.dumps(receipt))
        with self.assertRaisesRegex(ValueError, "metadata differs"):
            upload_completed_run(path)

    def test_history_upload_and_retry_keep_each_source_row(self):
        path = self.archive(
            names=("Same drug", "Same drug"),
            authorization_status="Authorized", marketing_status="Marketed",
        )
        first = upload_completed_run(path)
        self.assertEqual(first, upload_completed_run(path))
        with psycopg.connect(self.url) as conn:
            rows = conn.execute(
                "SELECT h.source_row_number, d.trade_name, h.price, "
                "h.authorization_status, h.marketing_status, h.detail_status, "
                "h.drug_id, r.row_count, r.scraped_at "
                "FROM public.drug_scrape_history h "
                "JOIN public.dim_drug d USING (drug_id) "
                "JOIN public.scrape_run r USING (scrape_run_id) "
                "ORDER BY h.source_row_number"
            ).fetchall()
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM public.scrape_run").fetchone()[0], 1)
        self.assertEqual(len(rows), 2)
        self.assertEqual([row[0] for row in rows], [1, 2])
        self.assertEqual(rows[0][1:6], ("Same drug", "Not priced", "Authorized", "Marketed", "ok"))
        self.assertEqual(rows[0][6], rows[1][6])
        self.assertEqual(rows[0][7], 2)
        self.assertIsNotNone(rows[0][8].tzinfo)

    def test_history_keeps_prices_from_different_runs(self):
        first = upload_completed_run(self.archive(price="20.00"))
        second = upload_completed_run(self.archive(price="25.00"))
        with psycopg.connect(self.url) as conn:
            rows = conn.execute(
                "SELECT scrape_run_id, price, drug_id FROM public.drug_scrape_history"
            ).fetchall()
        self.assertEqual({row[0]: row[1] for row in rows}, {
            first.run_id: "20.00", second.run_id: "25.00",
        })
        self.assertEqual(len({row[2] for row in rows}), 1)

    def test_history_matches_descriptions_with_repeated_registration_numbers(self):
        upload_completed_run(self.archive(names=("Description one", "Description two")))
        with psycopg.connect(self.url) as conn:
            rows = conn.execute(
                "SELECT h.source_row_number, d.trade_name, d.detail_register_number "
                "FROM public.drug_scrape_history h "
                "JOIN public.dim_drug d USING (drug_id) ORDER BY h.source_row_number"
            ).fetchall()
        self.assertEqual(rows, [(1, "Description one", "001234"), (2, "Description two", "001234")])

    def test_history_failure_rolls_back_bronze_and_run(self):
        upload_completed_run(self.archive())
        with psycopg.connect(self.url) as conn:
            conn.execute(
                "ALTER TABLE public.drug_scrape_history "
                "ADD CONSTRAINT reject_test_price CHECK (price <> 'reject')"
            )
        path = self.archive(price="reject")
        with self.assertRaises(psycopg.errors.CheckViolation):
            upload_completed_run(path)
        with psycopg.connect(self.url) as conn:
            for table in ("bronze.sfda_drugs", "public.scrape_run", "public.drug_scrape_history"):
                self.assertEqual(conn.execute(sql.SQL("SELECT COUNT(*) FROM {}").format(
                    sql.Identifier(*table.split("."))
                )).fetchone()[0], 1)
            conn.execute("ALTER TABLE public.drug_scrape_history DROP CONSTRAINT reject_test_price")
        self.assertFalse((path.parent / ".upload.lock").exists())
        upload_completed_run(path)
        with psycopg.connect(self.url) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM public.drug_scrape_history").fetchone()[0], 2)

    def test_missing_drug_dimension_rejects_whole_upload(self):
        path = self.archive()
        with psycopg.connect(self.url) as conn:
            conn.execute("DELETE FROM public.dim_drug")
        with self.assertRaisesRegex(ValueError, "no matching drug dimension"):
            upload_completed_run(path)
        with psycopg.connect(self.url) as conn:
            self.assertIsNone(conn.execute("SELECT to_regclass('bronze.sfda_drugs')").fetchone()[0])
        import_dimensions(Path(self.folder.name))
        upload_completed_run(path)

    def test_conflicting_history_is_rejected(self):
        path = self.archive()
        upload_completed_run(path)
        with psycopg.connect(self.url) as conn:
            conn.execute("UPDATE public.drug_scrape_history SET price = 'changed'")
        with self.assertRaisesRegex(ValueError, "history differs"):
            upload_completed_run(path)

    def test_conflicting_run_metadata_is_rejected(self):
        path = self.archive()
        upload_completed_run(path)
        with psycopg.connect(self.url) as conn:
            conn.execute("UPDATE public.scrape_run SET source_csv_sha256 = 'changed'")
        with self.assertRaisesRegex(ValueError, "metadata differs"):
            upload_completed_run(path)

    def test_upload_and_retry_preserve_source(self):
        path = self.archive()
        first = upload_completed_run(path)
        self.assertEqual(first, upload_completed_run(path))
        with psycopg.connect(self.url) as conn:
            rows = conn.execute(
                "SELECT trade_name, detail_register_number, price, scraped_at "
                "FROM bronze.sfda_drugs"
            ).fetchall()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][:3], ("دواء 'test'", "001234", "Not priced"))
        self.assertIsNotNone(rows[0][3].tzinfo)

    def test_new_manufacturer_columns(self):
        upload_completed_run(self.archive())
        upload_completed_run(self.archive(manufacturers=3))
        with psycopg.connect(self.url) as conn:
            self.assertEqual(conn.execute(
                'SELECT COUNT(*), COUNT("Manufacturer_3_name") FROM bronze.sfda_drugs'
            ).fetchone(), (2, 1))

    def test_conflicting_existing_hash_is_rejected(self):
        path = self.archive()
        upload_completed_run(path)
        with psycopg.connect(self.url) as conn:
            conn.execute("UPDATE bronze.sfda_drugs SET source_row_hash = 'changed'")
        with self.assertRaisesRegex(ValueError, "differs"):
            upload_completed_run(path)
        self.assertFalse((path.parent / ".upload.lock").exists())

    def test_failed_batch_rolls_back_rows_and_schema(self):
        upload_completed_run(self.archive())
        with psycopg.connect(self.url) as conn:
            conn.execute(
                "ALTER TABLE bronze.sfda_drugs ADD CHECK (trade_name <> 'reject')"
            )
        path = self.archive(names=("accepted", "reject"), manufacturers=3)
        with self.assertRaises(psycopg.errors.CheckViolation):
            upload_completed_run(path)
        with psycopg.connect(self.url) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM bronze.sfda_drugs").fetchone()[0], 1)
            self.assertEqual(conn.execute(
                "SELECT COUNT(*) FROM information_schema.columns "
                "WHERE table_schema = 'bronze' AND column_name = 'Manufacturer_3_name'"
            ).fetchone()[0], 0)
        self.assertFalse((path.parent / ".upload.lock").exists())

    def test_modified_archive_is_rejected(self):
        path = self.archive()
        with path.open("a", encoding="utf-8") as target:
            target.write("tampered")
        with self.assertRaisesRegex(ValueError, "no longer matches"):
            upload_completed_run(path)


if __name__ == "__main__":
    unittest.main()
