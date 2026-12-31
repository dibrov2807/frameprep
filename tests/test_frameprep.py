"""FramePrep regression tests. All fixtures are local and synthetic."""
import base64
import csv
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "frameprep.py"
SPEC = importlib.util.spec_from_file_location("frameprep", SCRIPT)
FP = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(FP)
# Synthetic one-pixel image (no personal files or external downloads).
PIXEL = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGOQn5AMAAHkAROu6vBHAAAAAElFTkSuQmCC")


class Batch(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.src = self.root / "source"
        self.src.mkdir()
        self.out = self.root / "out"

    def add(self, name, data):
        (self.src / name).write_bytes(data)

    def cli(self, *args, **kwargs):
        return subprocess.run([sys.executable, "-B", str(SCRIPT), *map(str, args)],
                              capture_output=True, text=True, **kwargs)

    def test_numeric_order_and_no_write(self):
        for num in (10, 2, 1):
            self.add(("01" if num == 1 else str(num)) + ".jpg", str(num).encode())
        self.add(".ignored.png", b"hidden")
        self.add("README.txt", b"notes")
        (self.src / "sub").mkdir()
        (self.src / "sub" / "5.jpg").write_bytes(b"nested")
        before = set(self.src.iterdir())
        p = self.cli("scan", self.src, "--json", "--expect", 3)
        self.assertEqual(p.returncode, 1)
        report = json.loads(p.stdout)
        self.assertEqual([x["source"] for x in report["files"]], ["01.jpg", "2.jpg", "10.jpg"])
        self.assertEqual(report["issues"], [dict(code="missing_numbers", ranges=[[3, 9]])])
        self.assertEqual(before, set(self.src.iterdir()))

    def test_duplicate_count_and_ranges(self):
        self.add("01-a.jpg", b"a")
        self.add("01-b.png", b"a")
        self.add("1000000000.jpg", b"new")
        p = self.cli("scan", self.src, "--expect", 4, "--json")
        self.assertEqual(p.returncode, 1)
        issues = {i["code"]: i for i in json.loads(p.stdout)["issues"]}
        self.assertEqual(set(issues), {"count_mismatch", "missing_numbers", "duplicate_number", "duplicate_content"})
        self.assertEqual(issues["missing_numbers"]["ranges"], [[2, 999999999]])
        self.assertEqual(issues["duplicate_content"]["files"], ["01-a.jpg", "01-b.png"])

    def test_successful_export_unicode_and_byte_integrity(self):
        self.add("01 — Первый.PNG", PIXEL)
        self.add("02 — 第二.png", b"different fixture")
        hashes = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in self.src.iterdir()}
        self.assertEqual(self.cli("scan", self.src, "--expect", 2).returncode, 0)
        p = self.cli("export", self.src, self.out, "--expect", 2)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(sorted(p.name for p in self.out.iterdir()), ["01.png", "02.png", "manifest.csv", "manifest.json"])
        report = json.loads((self.out / "manifest.json").read_text(encoding="utf-8"))
        with (self.out / "manifest.csv").open(newline="", encoding="utf-8") as fh:
            csvrows = list(csv.DictReader(fh))
        for row, csvrow in zip(report["files"], csvrows):
            self.assertEqual(row["sha256"], hashes[row["source"]])
            self.assertEqual(row["sha256"], csvrow["sha256"])
            self.assertEqual((self.out / row["exported"]).read_bytes(), (self.src / row["source"]).read_bytes())
            self.assertEqual(csvrow["source"], row["source"])
        self.assertEqual(hashes, {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in self.src.iterdir()})

    def test_existing_destination_refused(self):
        self.add("1.jpg", b"a")
        self.out.mkdir()
        (self.out / "01.jpg").write_bytes(b"do not replace")
        self.assertEqual(self.cli("export", self.src, self.out).returncode, 2)
        self.assertEqual((self.out / "01.jpg").read_bytes(), b"do not replace")
        self.assertEqual(len(list(self.out.iterdir())), 1)

    def test_source_and_nested_destinations_refused(self):
        self.add("без номера.png", PIXEL)
        for dest in [self.src, self.src / "nested"]:
            self.assertEqual(self.cli("export", self.src, dest).returncode, 2)
        self.assertEqual([p.name for p in self.src.iterdir()], ["без номера.png"])

    def test_empty_input_never_exported(self):
        p = self.cli("export", self.src, self.out, "--allow-warnings")
        self.assertEqual(p.returncode, 1)
        self.assertFalse(self.out.exists())

    def test_warning_requires_explicit_opt_in(self):
        self.add("1.jpg", b"identical")
        self.add("2.jpg", b"identical")
        self.assertEqual(self.cli("export", self.src, self.out).returncode, 1)
        self.assertFalse(self.out.exists())
        self.assertEqual(self.cli("export", self.src, self.out, "--allow-warnings").returncode, 0)
        self.assertIn("duplicate_content", (self.out / "manifest.json").read_text())

    def test_no_follow_links(self):
        self.add("photo.jpg", b"file")
        try:
            (self.src / "link.jpg").symlink_to(self.src / "photo.jpg")
        except OSError:
            self.skipTest("symlink not available to this account")
        report = json.loads(self.cli("scan", self.src, "--json").stdout)
        self.assertEqual([r["source"] for r in report["files"]], ["photo.jpg"])
        self.out.symlink_to(self.root / "missing")
        self.assertEqual(self.cli("export", self.src, self.out).returncode, 2)
        self.assertFalse((self.root / "missing").exists())

    def test_json_is_lossless_and_csv_neutralizes_formulas(self):
        self.add("=SUM(1,2).jpg", b"fixture")
        self.assertEqual(self.cli("export", self.src, self.out).returncode, 0)
        with (self.out / "manifest.csv").open(newline="") as fh:
            self.assertEqual(next(csv.DictReader(fh))["source"], "'=SUM(1,2).jpg")
        row = json.loads((self.out / "manifest.json").read_text())["files"][0]
        self.assertEqual(row["source"], "=SUM(1,2).jpg")

    def test_changed_source_causes_rollback(self):
        self.add("01.jpg", b"before one")
        self.add("02.jpg", b"before two")
        report = FP.scan(self.src)
        self.add("02.jpg", b"after two")
        with self.assertRaisesRegex(ValueError, "changed"):
            FP.export(self.src, self.out, report)
        self.assertFalse(self.out.exists())
        self.assertEqual((self.src / "02.jpg").read_bytes(), b"after two")

    def test_probe_dependency_only_when_requested(self):
        self.add("1.png", PIXEL)
        with patch.object(shutil, "which", return_value=None):
            self.assertEqual(FP.scan(self.src)["count"], 1)
            with self.assertRaisesRegex(ValueError, "ffprobe"):
                FP.scan(self.src, probe=True)

    def test_missing_source_and_invalid_count(self):
        self.assertEqual(self.cli("scan", self.root / "missing").returncode, 2)
        self.assertEqual(self.cli("scan", self.src, "--expect", -1).returncode, 2)

    def test_probe_reads_video_only(self):
        self.add("1.png", PIXEL)
        self.add("2.mov", b"synthetic stand-in")
        response = subprocess.CompletedProcess([], 0, stdout=b'{"streams":[{"codec_name":"h264","width":16,"height":10}],"format":{"duration":"1.0"}}')
        with patch.object(shutil, "which", return_value="ffprobe"), patch.object(subprocess, "run", return_value=response) as run:
            report = FP.scan(self.src, probe=True)
        self.assertEqual(run.call_count, 1)
        self.assertEqual(report["files"][1]["probe"]["duration_seconds"], 1)
        self.assertNotIn("probe", report["files"][0])


if __name__ == "__main__":
    unittest.main()
