# -*- coding: utf-8 -*-
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from battery_core import ensure_output_allowed, publish_files
from origin_backend import render as origin_render


class OutputSafetyTests(unittest.TestCase):
    def test_default_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "a.tif"
            target.write_text("old", encoding="utf-8")
            with self.assertRaises(FileExistsError):
                ensure_output_allowed([str(target)])
            self.assertEqual(target.read_text(encoding="utf-8"), "old")

    def test_force_publish_removes_backup(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            staged = root / "new.tif"
            final = root / "a.tif"
            staged.write_text("new", encoding="utf-8")
            final.write_text("old", encoding="utf-8")
            publish_files([str(staged)], [str(final)], force=True)
            self.assertEqual(final.read_text(encoding="utf-8"), "new")
            self.assertFalse(Path(str(final) + ".battery-backup").exists())

    def test_origin_stub_declares_seam(self):
        with self.assertRaises(NotImplementedError):
            origin_render({}, ".")


if __name__ == "__main__":
    unittest.main()
