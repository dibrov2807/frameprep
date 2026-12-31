# Contributing to FramePrep

A useful bug report tells us exactly which files were accepted, missed or misordered. Include the command, the tool's output, your operating system and `python3 --version`. For a problem with `--probe`, include `ffprobe -version` too.

Use a tiny synthetic folder to reproduce the problem, such as the two colored PNGs in the [README](README.md). Invent filenames rather than attaching a real order. Reports and manifests can expose personal names and directory paths: do not share client photos, logs containing private paths, licensed media, or credentials.

## Making a change

1. Start with a failing test that uses synthetic files in a temporary directory.
2. Keep normal scan and export operations local. Neither operation should alter input files. Export must not overwrite an existing output directory.
3. Run the test suite from the project root, then try the relevant CLI command from the README:

   ```sh
   python3 -m unittest discover -s tests -v
   python3 frameprep.py --help
   ```

4. Describe what changed for the editor and how you checked it. If you did not test a platform, optional dependency or file type, say so. If you change command flags or report formats, update the README in the same patch.

The project is distributed under the [MIT License](LICENSE).
