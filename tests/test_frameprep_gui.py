"""Desktop wrapper tests; optional real Tk smoke: FRAMEPREP_TK_TEST=1."""
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

import frameprep_gui as gui


class DesktopTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.input = self.base / "Папка; исходники"
        self.input.mkdir()
        (self.input / "02 Фото.jpg").write_bytes(b"synthetic-photo")
        (self.input / "04 Клип.mov").write_bytes(b"synthetic-video")

    def test_preview_copy_and_reject_modified(self):
        report = gui.run_cli("scan", self.input, 2)
        self.assertIn("Пропуски", gui.report_text(report))
        self.assertEqual(["02 Фото.jpg", "04 Клип.mov"], [r["source"] for r in report["files"]])
        out = gui.new_destination(self.base, "Копии", self.input)
        self.assertFalse(out.exists())
        gui.export_reviewed(self.input, 2, False, out, report)
        self.assertEqual((self.input / "04 Клип.mov").read_bytes(), (out / "02.mov").read_bytes())
        self.assertEqual(2, json.loads((out / "manifest.json").read_text(encoding="utf-8"))["count"])
        with self.assertRaises(ValueError):
            gui.new_destination(self.base, "Копии", self.input)
        (self.input / "02 Фото.jpg").write_bytes(b"edited")
        with self.assertRaisesRegex(ValueError, "изменились"):
            gui.export_reviewed(self.input, 2, False, self.base / "other", report)
        self.assertFalse((self.base / "other").exists())

    def test_metadata_preview(self):
        report = {"count": 1, "issues": [], "files": [
            {"source": "пример.mov", "exported": "01.mov", "probe": {
                "codec_name": "h264", "width": 640, "height": 360, "duration_seconds": 4.12}}]}
        self.assertIn("h264 · 640×360 · 4.1 с", gui.report_text(report))

    def test_input_validation(self):
        self.assertIsNone(gui.parse_expect(" "))
        self.assertEqual(gui.parse_expect("20"), 20)
        for val in ("-1", "abc", "4.5"):
            with self.assertRaises(ValueError):
                gui.parse_expect(val)
        for val in ("", ".", "..", "foo/bar", "foo\\bar"):
            with self.assertRaises(ValueError):
                gui.new_destination(self.base, val, self.input)
        with self.assertRaises(ValueError):
            gui.new_destination(self.input, "nested", self.input)

    @unittest.skipUnless(os.environ.get("FRAMEPREP_TK_TEST") == "1", "opt-in graphical Tk smoke")
    def test_window_scan_cancel_confirm_export(self):
        import tkinter as tk
        root = tk.Tk()
        self.addCleanup(root.destroy)
        root.withdraw()
        app = gui.FramePrepUI(root)

        def wait_for_worker():
            limit = time.monotonic() + 10
            while app.busy and time.monotonic() < limit:
                root.update()
                time.sleep(0.01)
            self.assertFalse(app.busy, "GUI worker did not finish in time")

        app.source.set(str(self.input))
        app.expected.set("2")
        self.assertTrue(app.save_btn.instate(["disabled"]))
        app.scan_btn.invoke()
        self.assertTrue(app.busy)
        wait_for_worker()
        self.assertIn("Пропуски", app.log.get("1.0", "end"))
        self.assertTrue(app.save_btn.instate(["!disabled"]))
        out = self.base / "Нумерация"
        with patch.object(app.fd, "askdirectory", return_value=str(self.base)), \
             patch.object(app.sd, "askstring", return_value=out.name), \
             patch.object(app.mb, "showinfo"), \
             patch.object(app.mb, "askyesno", side_effect=[False, True, False, True, True]):
            app.save_btn.invoke()  # decline warnings
            self.assertFalse(out.exists())
            app.save_btn.invoke()  # accept warning but cancel export
            self.assertFalse(out.exists())
            app.save_btn.invoke()  # explicitly confirm
            wait_for_worker()
            self.assertTrue((out / "02.mov").is_file())
        app.expected.set("3")
        self.assertTrue(app.save_btn.instate(["disabled"]))


if __name__ == "__main__":
    unittest.main()
