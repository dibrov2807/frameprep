# FramePrep

Check a folder of photos or animated clips before handing it to a video editor. FramePrep lists the files in natural filename order, flags gaps or repeated leading numbers, finds byte-for-byte duplicates, and exports numbered copies with a manifest that maps them back to their sources. It runs locally. No account or media upload is needed.

This new project grew out of a recurring job at Dibrov Studio: an editor expects a set number of shots, but downloads may contain another take, a renamed duplicate, or a missing shot. FramePrep checks the handoff; it does not animate photos, decide which take is best, or infer the chronological order of people's lives. There are no confirmed external users or independent usage figures yet.

Source code: [github.com/dibrov2807/frameprep](https://github.com/dibrov2807/frameprep).

## Desktop window

The Russian-language desktop interface uses Python 3.8+ with Tk (the `tkinter` module); nothing is installed automatically. It uses the same local checks and export as the command line.

- **macOS:** open `FramePrep.command` or run `./FramePrep.command` in the project directory. If downloading a ZIP loses execute permission, use `chmod +x FramePrep.command` first.
- **Windows:** open `FramePrep.bat`. The launcher uses `py -3` if available, otherwise `python`.
- **Direct launch:** `python3 frameprep_gui.py` (or `py -3 frameprep_gui.py` on Windows).

Select the input folder with **«Выбрать папку…»**. Optionally enter the expected count or enable video metadata (requires `ffprobe`). Click **«1. Проверить»** to read the report and **«2. Сохранить копии…»** to choose a parent directory and a new folder name. Review any warnings and confirm the export. Originals stay where they are, and export is always to a new directory outside the input.

## Command line

From the directory containing `frameprep.py`, use Python 3.8 or later. The command line needs no third-party Python packages. Use `--help` on either command for its options.

```sh
python3 frameprep.py scan "/path/to/selected-photos" --expect 20
python3 frameprep.py scan "/path/to/selected-photos" --expect 20 --json
python3 frameprep.py export "/path/to/selected-photos" "/path/to/edit-ready" --expect 20
```

- **Scan first.** Nothing is written by a scan. Only files at the top level of the input folder are checked. Subfolders, hidden files and symlinks are skipped. Arrange filenames in your intended editing order first. Natural ordering puts `shot2` before `shot10`; numbering warnings use leading numbers, so use names like `02-shot` for that check.
- **Read the warnings.** A SHA-256 match identifies copies with the same bytes. It will not find different encodes of the same scene. A matching file count alone does not mean every shot is present. Use `--probe` to request video metadata (codec, dimensions and duration when available) from a separately installed `ffprobe`; scanning by name and hash does not require it.
- **Export to a new folder outside the input.** The parent of the new folder must already exist. The input files are never renamed or edited. Resolve warnings before exporting, or use `--allow-warnings` if you have reviewed them and deliberately want all the listed files. This is not a deduplication command.
- **Keep the manifests with the handoff.** The export includes numbered media files, `manifest.csv` for a spreadsheet, and `manifest.json` for scripts. Check the original filenames before sharing a manifest: a filename can identify a client even if the exported media are renamed.

Common accepted extensions include JPG, PNG, TIFF, HEIC, DNG, MP4, MOV and WebM. Normal scan uses the extension and the file bytes; it does not validate that a photo decodes. Hashing large video batches reads all of their content and can take time.

For scripts: `scan` exits with 0 for a clean batch, 1 for warnings, and 2 for an input, argument or access error. `export` exits with 0 for success, 1 when warnings or an empty batch prevent the export, and 2 for an input, argument or access error. Warnings you allow on export are retained in the JSON manifest.

## Try it with two synthetic images

This self-contained example makes a new temporary directory and two different tiny PNGs using just Python. Run the following in a POSIX shell from the project directory:

```sh
demo="$(mktemp -d "${TMPDIR:-/tmp}/frameprep-demo.XXXXXX")"
python3 - "$demo" <<'PYTHON'
import binascii, pathlib, struct, sys, zlib
folder = pathlib.Path(sys.argv[1]) / "input"
folder.mkdir()
def chunk(kind, data):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", binascii.crc32(kind + data))
for i, rgb in enumerate((bytes((35, 75, 120)), bytes((185, 95, 55))), 1):
    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(b"\x00" + rgb)) + chunk(b"IEND", b""))
    (folder / f"{i:02}-swatch.png").write_bytes(png)
PYTHON
python3 frameprep.py scan "$demo/input" --expect 2
python3 frameprep.py export "$demo/input" "$demo/handoff" --expect 2
ls "$demo/handoff"
```

The handoff should contain `01.png`, `02.png`, `manifest.csv` and `manifest.json`; the originals remain in `input`. All files in this example are synthetic. No client photos or films are distributed with it.

## По-русски

FramePrep помогает сверить подборку перед монтажом. Откройте FramePrep.command (Mac) или FramePrep.bat (Windows) для окна с кнопками. Если нужно 20 кадров, укажите количество в окне или запустите `scan` с `--expect 20`: проверка покажет расхождения и точные копии, но не удалит их. Проверьте порядок сами и сохраните копии в новую папку через окно или командой `export`. Исходники останутся на месте; рядом с пронумерованными копиями будут таблица CSV и JSON со связью между старыми и новыми именами.

[Contributing](CONTRIBUTING.md) · [MIT License](LICENSE)
