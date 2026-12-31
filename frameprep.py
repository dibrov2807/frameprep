#!/usr/bin/env python3
"""FramePrep: inspect and number a media batch locally. Python 3.8+."""
import argparse
import csv
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import unicodedata
from contextlib import contextmanager

VERSION = "0.1.0"
PHOTO = set(".avif .bmp .gif .heic .heif .jpeg .jpg .png .tif .tiff .webp .dng".split())
VIDEO = set(".avi .m4v .mkv .mov .mp4 .mpeg .mpg .mts .m2ts .mxf .webm".split())
CHUNK = 1024 * 1024
FIELDS = ("position", "source", "exported", "kind", "number", "bytes", "sha256")


def natural_key(name):
    """Numeric chunks compare by value. Original name breaks normalization ties."""
    normalized = unicodedata.normalize("NFC", name).casefold()
    return ([(1, int(s)) if s.isascii() and s.isdigit() else (0, s)
             for s in re.split(r"([0-9]+)", normalized)], normalized, name)


def missing_ranges(numbers):
    """Compact inclusive intervals, never allocate a list up to a filename's ID."""
    last = 0
    gaps = []
    for num in sorted(set(numbers)):
        if num > last + 1:
            gaps.append([last + 1, num - 1])
        last = max(last, num)
    return gaps


@contextmanager
def open_original(path):
    # Don't follow a symlink introduced between discovery and the read.
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) |
                 getattr(os, "O_BINARY", 0) | getattr(os, "O_NONBLOCK", 0))
    with os.fdopen(fd, "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError("Not a regular file: " + path.name)
        yield stream


def transfer(path, destination=None):
    """Compute SHA-256 over exactly the bytes that are inspected/copied."""
    digest = hashlib.sha256()
    size = 0
    with open_original(path) as src:
        for chunk in iter(lambda: src.read(CHUNK), b""):
            size += len(chunk)
            digest.update(chunk)
            if destination is not None:
                destination.write(chunk)
    return size, digest.hexdigest()


def probe_video(path, executable):
    # Only local file/pipe protocols; do not follow URLs in untrusted playlists.
    command = [executable, "-v", "error", "-protocol_whitelist", "file,pipe",
               "-select_streams", "v:0", "-show_entries",
               "stream=codec_name,width,height:format=duration", "-of", "json", str(path)]
    try:
        result = subprocess.run(command, capture_output=True, timeout=20, check=True)
        data = json.loads(result.stdout)
        stream = (data.get("streams") or [{}])[0]
        if not stream.get("codec_name"):
            raise ValueError("no video stream")
        meta = {k: stream[k] for k in ("codec_name", "width", "height") if k in stream}
        duration = data.get("format", {}).get("duration")
        if duration not in (None, "N/A"):
            value = float(duration)
            if math.isfinite(value):
                meta["duration_seconds"] = value
        return meta
    except (OSError, ValueError, TypeError, subprocess.SubprocessError) as err:
        raise ValueError("Could not inspect video " + path.name) from err


def scan(folder, expect=None, probe=False):
    if not folder.is_dir():
        raise ValueError("Input must be an existing directory")
    executable = shutil.which("ffprobe") if probe else None
    if probe and executable is None:
        raise ValueError("--probe requires ffprobe on PATH (ordinary scan does not)")
    paths = sorted((p for p in folder.iterdir()
                    if not p.name.startswith(".") and p.suffix.lower() in PHOTO | VIDEO
                    and not p.is_symlink() and p.is_file()), key=lambda p: natural_key(p.name))
    by_num, by_hash, rows, issues = {}, {}, [], []
    width = max(2, len(str(len(paths))))
    for idx, path in enumerate(paths, 1):
        size, digest = transfer(path)
        match = re.match(r"[0-9]+", path.stem)
        num = int(match.group()) if match else None
        if num is not None:
            by_num.setdefault(num, []).append(path.name)
        by_hash.setdefault(digest, []).append(path.name)
        row = dict(position=idx, source=path.name, exported=str(idx).zfill(width) + path.suffix.lower(),
                   kind="video" if path.suffix.lower() in VIDEO else "photo",
                   number=num, bytes=size, sha256=digest)
        rows.append(row)
        if not size:
            issues.append(dict(code="empty_file", source=path.name))
        if probe and row["kind"] == "video":
            try:
                row["probe"] = probe_video(path, executable)
            except ValueError:
                issues.append(dict(code="probe_failed", source=path.name))
    if not rows:
        issues.append(dict(code="no_media"))
    if expect is not None and expect != len(rows):
        issues.append(dict(code="count_mismatch", expected=expect, found=len(rows)))
    gaps = missing_ranges(by_num)
    if gaps:
        issues.append(dict(code="missing_numbers", ranges=gaps))
    for num, names in sorted(by_num.items()):
        if len(names) > 1:
            issues.append(dict(code="duplicate_number", number=num, files=names))
    for digest, names in by_hash.items():
        if len(names) > 1:
            issues.append(dict(code="duplicate_content", sha256=digest, files=names))
    return dict(schema_version=1, count=len(rows), files=rows, issues=issues)


def csv_cell(value):
    # Keep formula-prefixed filenames inert in common spreadsheet applications.
    if isinstance(value, str) and (value.startswith(("\r", "\n", "\t")) or
                                   value.lstrip().startswith(("=", "+", "-", "@"))):
        return "'" + value
    return value


def export(source, output, report):
    source = source.resolve(strict=True)
    # Check before resolving the last component: reject even dangling symlinks.
    if os.path.lexists(str(output)):
        raise ValueError("Destination already exists. Choose a NEW directory.")
    output = output.resolve()
    if output == source or source in output.parents:
        raise ValueError("Destination cannot be inside the source directory.")
    if not output.parent.is_dir():
        raise ValueError("Destination parent directory must already exist.")
    output.mkdir(mode=0o700, exist_ok=False)
    created = []
    def new(path, mode, **kwargs):
        handle = path.open(mode, **kwargs)
        created.append(path)
        return handle
    try:
        for row in report["files"]:
            with new(output / row["exported"], "xb") as target:
                size, digest = transfer(source / row["source"], target)
            if (size, digest) != (row["bytes"], row["sha256"]):
                raise ValueError("Source changed during export: " + row["source"])
        with new(output / "manifest.json", "x", encoding="utf-8") as fh:
            json.dump(report, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        with new(output / "manifest.csv", "x", encoding="utf-8", newline="") as fh:
            writer = csv.writer(fh)
            writer.writerow(FIELDS)
            writer.writerows([csv_cell(row.get(k)) for k in FIELDS] for row in report["files"])
    except BaseException:
        for path in reversed(created):
            try:
                path.unlink()
            except OSError:
                pass
        try:
            output.rmdir()  # Leaves any files not created by this invocation alone.
        except OSError:
            pass
        raise


def print_report(report):
    print("Found %d media file(s)." % report["count"])
    for row in report["files"]:
        print("  %s  <-  %s" % (row["exported"], row["source"]))
    for issue in report["issues"]:
        print("Warning: " + json.dumps(issue, ensure_ascii=False))
    if not report["issues"]:
        print("No issues found.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version="FramePrep " + VERSION)
    actions = parser.add_subparsers(dest="action", required=True)
    for action, desc in (("scan", "Inspect only; never writes files."), ("export", "Write verified numbered copies to a NEW directory.")):
        sub = actions.add_parser(action, help=desc)
        sub.add_argument("input", type=Path, help="Directory to inspect (top level only)")
        if action == "export":
            sub.add_argument("output", type=Path, help="New directory outside the input directory")
            sub.add_argument("--allow-warnings", action="store_true", help="Export despite reported issues")
        else:
            sub.add_argument("--json", action="store_true", help="Write machine-readable report to stdout")
        sub.add_argument("--expect", type=int, help="Expected number of unique filenames (duplicates still count)")
        sub.add_argument("--probe", action="store_true", help="Read video metadata using ffprobe (optional)")
    args = parser.parse_args(argv)
    if args.expect is not None and args.expect < 0:
        parser.error("--expect cannot be negative")
    try:
        folder = args.input.resolve(strict=True)
        report = scan(folder, args.expect, args.probe)
        if args.action == "scan":
            if args.json:
                print(json.dumps(report, ensure_ascii=False, indent=2))
            else:
                print_report(report)
            return 1 if report["issues"] else 0
        if not report["files"] or (report["issues"] and not args.allow_warnings):
            print_report(report)
            print("No files written." + (" Review issues; --allow-warnings overrides warnings."
                  if report["files"] else " No supported media to export."), file=sys.stderr)
            return 1
        export(folder, args.output, report)
        print("Exported %d file(s) to %s" % (report["count"], args.output.resolve()))
        if report["issues"]:
            print("Warnings retained in manifest.json.")
        return 0
    except (ValueError, OSError) as err:
        print("FramePrep: " + str(err), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
