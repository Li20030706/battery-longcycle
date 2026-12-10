# -*- coding: utf-8 -*-
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import battery_core as core
from battery_cycle import main
from batch_mode import choose_backup, parse_backup_name, run_batch


class BackupNameTests(unittest.TestCase):
    def test_host_and_no_host_names_normalize_to_same_prefix(self):
        hosted = parse_backup_name(
            "Cell A_192.0.2.1-BTS9-1-2-1234567890_20260101000000.nda"
        )
        plain = parse_backup_name("Cell A-240125-1-2-1234567890.nda")
        self.assertEqual(hosted["acquisition_id"], "1234567890")
        self.assertEqual(hosted["timestamp"], "20260101000000")
        self.assertEqual(hosted["sample_prefix"], "Cell A")
        self.assertEqual(hosted["group_key"], plain["group_key"])

    def test_case_variants_share_group(self):
        first = parse_backup_name("CuSA 0.2A-240125-1-2-1234567890.nda")
        second = parse_backup_name("Cusa 0.2A-240125-1-2-1234567890.nda")
        self.assertEqual(first["group_key"], second["group_key"])


class BackupSelectionTests(unittest.TestCase):
    def test_keep_max_cycles_then_latest_timestamp(self):
        records = [
            {"path": "a", "status": "ok", "cycles": 10, "timestamp": "20260101000000"},
            {"path": "b", "status": "ok", "cycles": 20, "timestamp": "20260101000000"},
            {"path": "c", "status": "ok", "cycles": 20, "timestamp": "20260102000000"},
        ]
        winner, reason = choose_backup(records)
        self.assertEqual(winner["path"], "c")
        self.assertEqual(reason, "latest_timestamp")

    def test_batch_failure_skips_and_summarizes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "input"
            output = Path(tmp) / "output"
            (root / "date1").mkdir(parents=True)
            (root / "date2").mkdir()
            files = [
                root / "date1" / "A-240125-1-1-1111111111_20260101000000.nda",
                root / "date1" / "A-240125-1-1-1111111111_20260102000000.nda",
                root / "date2" / "B-240125-1-1-2222222222.nda",
                root / "date2" / "C-240125-1-1-3333333333.nda",
            ]
            for path in files:
                path.write_bytes(b"x")

            def inspector(path):
                name = Path(path).name
                if name.startswith("B-"):
                    raise ValueError("bad file")
                cycles = 20 if "20260102" in name else 10 if name.startswith("A-") else 5
                return {"status": "ok", "cycles": cycles}

            calls = []

            def processor(source, outdir):
                calls.append((Path(source).name, Path(outdir)))
                if Path(source).name.startswith("C-"):
                    raise ValueError("render failed")
                return ["ok.tif"]

            summary = run_batch(root, output, processor, inspector=inspector)
            self.assertEqual(summary["total_files"], 4)
            self.assertEqual(summary["group_count"], 3)
            self.assertEqual(summary["render_success"], 1)
            self.assertEqual(summary["duplicate_skipped"], 1)
            self.assertEqual(summary["inspection_failures"], 1)
            self.assertEqual(len(summary["render_failures"]), 1)
            self.assertEqual(calls[0][0], "A-240125-1-1-1111111111_20260102000000.nda")
            self.assertEqual(calls[0][1], output / "date1")
            self.assertTrue((output / "batch_summary.json").is_file())
            self.assertTrue((output / "batch_summary.md").is_file())
            saved = json.loads((output / "batch_summary.json").read_text(encoding="utf-8"))
            self.assertEqual(saved["render_success"], 1)


class BatchCliIntegrationTests(unittest.TestCase):
    def test_main_batch_summary_records_existing_output_paths(self):
        fixture = Path(__file__).parent / "data" / "valid_two_cycle.nda"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "input"
            output = Path(tmp) / "output"
            (root / "date1").mkdir(parents=True)
            source = root / "date1" / "Cell-240125-1-1-1234567890_20260101000000.nda"
            source.write_bytes(fixture.read_bytes())

            def fake_render(spec, outdir, force=False, matlab_bin=None):
                paths = core.output_paths(spec, outdir, "matlab")
                for path in paths:
                    target = Path(path)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(b"synthetic")
                return paths

            with mock.patch("matlab_backend.render", side_effect=fake_render):
                result = main(
                    [
                        str(root),
                        "--batch",
                        "--outdir",
                        str(output),
                        "--mass-mg",
                        "50",
                        "--matlab-bin",
                        "unused-matlab",
                        "--force",
                    ]
                )
            self.assertEqual(result, 0)
            summary = json.loads((output / "batch_summary.json").read_text(encoding="utf-8"))
            self.assertEqual(summary["render_success"], 1)
            outputs = summary["groups"][0]["kept"]["outputs"]
            self.assertIsInstance(outputs, list)
            self.assertGreaterEqual(len(outputs), 5)
            self.assertTrue(all(Path(path).is_file() for path in outputs))
            self.assertTrue(any(path.endswith(".tif") for path in outputs))
            self.assertTrue(any(path.endswith(".fig") for path in outputs))


if __name__ == "__main__":
    unittest.main()
