"""Check unattended job success, failure and overlapping-run protection."""

import io
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

from drug_registry.cli.scrape import main
from drug_registry.exports.postgres.bronze import UploadResult
from drug_registry.pipeline import IncompleteScrapeError, ScrapeSummary


class ScraperCliTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.output = Path(self.folder.name) / "drugs.csv"
        self.argv = ["scrape", "--end", "0", "--output", str(self.output)]

    def test_success_archives_before_uploading(self):
        summary = ScrapeSummary(drugs=1)
        archived = self.output.parent / "runs" / summary.scrape_run_id / "sfda_drugs.csv"
        steps = Mock()
        steps.scrape = AsyncMock(return_value=summary)
        steps.archive.return_value = archived
        steps.upload.return_value = UploadResult(summary.scrape_run_id, 1)
        with patch("sys.argv", self.argv), redirect_stdout(io.StringIO()):
            with patch.multiple(
                "drug_registry.cli.scrape", scrape=steps.scrape,
                archive_successful_run=steps.archive,
                import_dimensions=steps.dimensions, upload_completed_run=steps.upload,
            ):
                self.assertEqual(main(), 0)
        self.assertEqual([call[0] for call in steps.mock_calls], [
            "scrape", "archive", "dimensions", "upload",
        ])
        steps.scrape.assert_awaited_once_with(0, 0, 20, self.output)
        steps.upload.assert_called_once_with(archived)
        self.assertFalse(self.output.with_suffix(".scrape.lock").exists())

    def test_incomplete_scrape_exits_without_uploading(self):
        failure = IncompleteScrapeError(ScrapeSummary(failed_pages=1), self.output)
        with patch("sys.argv", self.argv), redirect_stderr(io.StringIO()):
            with patch("drug_registry.cli.scrape.scrape", AsyncMock(side_effect=failure)):
                with patch("drug_registry.cli.scrape.upload_completed_run") as upload:
                    self.assertEqual(main(), 1)
        upload.assert_not_called()
        self.assertFalse(self.output.with_suffix(".scrape.lock").exists())

    def test_upload_failure_exits_nonzero_and_releases_lock(self):
        with patch("sys.argv", self.argv), redirect_stderr(io.StringIO()), redirect_stdout(io.StringIO()):
            with patch.multiple(
                "drug_registry.cli.scrape",
                scrape=AsyncMock(return_value=ScrapeSummary(drugs=1)),
                archive_successful_run=Mock(return_value=self.output),
                import_dimensions=Mock(),
                upload_completed_run=Mock(side_effect=RuntimeError("Database unavailable")),
            ):
                self.assertEqual(main(), 1)
        self.assertFalse(self.output.with_suffix(".scrape.lock").exists())

    def test_existing_lock_prevents_an_overlapping_scrape(self):
        lock = self.output.with_suffix(".scrape.lock")
        lock.touch()
        with patch("sys.argv", self.argv), redirect_stderr(io.StringIO()):
            with patch("drug_registry.cli.scrape.scrape", new_callable=AsyncMock) as scrape:
                self.assertEqual(main(), 1)
        scrape.assert_not_called()
        self.assertTrue(lock.exists())


if __name__ == "__main__":
    unittest.main()
