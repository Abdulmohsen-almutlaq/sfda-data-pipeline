"""Check the VPS shell runner without starting Docker or scraping."""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


@unittest.skipUnless(os.name == "posix" and shutil.which("sh"), "Linux shell checks")
class PipelineRunnerTests(unittest.TestCase):
    def run_pipeline(self, scraper_exit):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "scripts").mkdir()
            runner = root / "scripts/run_pipeline.sh"
            source = Path(__file__).resolve().parents[1] / "scripts/run_pipeline.sh"
            shutil.copyfile(source, runner)
            docker = root / "docker"
            docker.write_text(
                '#!/bin/sh\n'
                'printf "%s\\n" "$*" >> "$CALLS_FILE"\n'
                'case "$*" in\n'
                '  *"run --rm -T scraper"*) exit "$SCRAPER_EXIT_CODE" ;;\n'
                'esac\n'
                'exit 0\n', encoding="utf-8",
            )
            docker.chmod(0o755)
            calls = root / "calls.txt"
            result = subprocess.run(
                ["sh", str(runner), "--end", "0"], capture_output=True, text=True,
                env={**os.environ, "PATH": str(root) + os.pathsep + os.environ["PATH"],
                     "CALLS_FILE": str(calls), "SCRAPER_EXIT_CODE": str(scraper_exit)},
            )
            return result, calls.read_text().splitlines()

    def test_scraper_failure_skips_dbt_and_preserves_exit_code(self):
        result, calls = self.run_pipeline(7)
        self.assertEqual(result.returncode, 7, result.stderr)
        self.assertEqual(calls, [
            "compose up -d --wait postgres", "compose run --rm -T scraper --end 0",
        ])

    def test_success_runs_dbt_after_scraping(self):
        result, calls = self.run_pipeline(0)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(calls[-2:], [
            "compose run --rm -T scraper --end 0", "compose run --rm -T dbt build",
        ])


if __name__ == "__main__":
    unittest.main()
