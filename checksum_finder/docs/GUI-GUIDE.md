# Checksum Finder 0.2.0 — Graphical frontend

This is the first GUI candidate. The protected 0.1.1 terminal interface, numbered fallback and command-line workflow are retained. Native Qt execution remains to be validated.

## Launch

From the extracted source root, use a Python environment with optional PyQt6 installed (for example, `python3 -m pip install -r checksum_finder/gui/requirements.txt` in a virtual environment). Run `python3 main.py --gui`. `python3 main.py`, `--tui`, `--terminal` and the existing launchers retain their previous behaviour. No Qt is necessary for those modes.

## First indexed search

1. Open **Catalogue → Initialise database**. Choose a new database path, confirm and run. If you already have a catalogue, use Select database instead, or simply use the existing selected database.
2. Open **Catalogue → Register location**. Choose a directory and optional label. Registering is not indexing.
3. Open **Catalogue → Index / refresh**. Check the desired locations (none selected means all), choose incremental refresh, select algorithms and file-type scope. Run. The activity log shows progress and the completion summary; an indeterminate bar does not imply a known percentage. Existing GUI actions are disabled until the operation completes.
4. Select **Checksum** in the search bar and **Catalogue** as the mode. Paste a complete MD5, SHA-1, SHA-256 or SHA-512 digest. The label identifies the algorithm. Click Search or press F5. To find a digest by filename first, choose Manual.
5. Select a matching result to see full path, size, recorded availability and the four checksum fields. Verify calculates fresh observations without silently changing the stored catalogue. Find copies switches to reference-file search. Copy path and Copy checksum use the desktop clipboard. Open file and Open folder require explicit actions.

Use **Filters** for location selection, missing-record inclusion, recursive live search, file types, manual search kind and advanced fields, duplicate ordering and fresh duplicate verification. Choose Duplicates to browse groups; expand each group to inspect its members. Group totals describe the original group snapshot and logical bytes, not physical recoverable space.

## Management and export

Catalogue contains registration, reconnection, indexing, information, complete catalogue export, initialisation, selection, backup, restoration, integrity check and optimisation. Search → Export results / Export selected exports the current result snapshot. Catalogue export defaults to CSV and includes offline and missing records; choose other formats or filters in its form. The engine appends the selected extension and refuses overwrites. Confirm a suggested extension correction if needed. Cached hashes are not fresh verification; manifest exports omit unhashed entries.

Tools → Configuration and Edit preferences use the existing operational configuration. View → Theme chooses System, Light or Dark, based on Repolina's chrome colours. The GUI stores window geometry, splitter, dock state and theme in `gui.conf` next to `config.json`. Both interfaces use the same catalogue and configuration. F1 displays the same bundled terminal guide with a GUI introduction.

## Cancellation and limits

The graphical frontend launches one local worker process per operation, delegates to existing APIs and receives progress/results. On POSIX, Cancel sends SIGINT and waits for normal cleanup; the active index transaction rolls back, while earlier committed locations may remain indexed. Windows safe cancellation is not implemented; wait for completion. Closing the window during an operation is refused. Read-only or mutating operations are serialised within the GUI; simultaneous TUI/CLI sessions remain subject to existing database/configuration safeguards. No new database schema is introduced. GUI state files are not added to the protected-path set in this candidate: exclude the configuration directory from scans if necessary. The core's existing memory-resident result limits remain.
