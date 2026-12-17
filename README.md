<p align="center">
  <a href="https://github.com/brunonlinespace/checksum-finder">
    <img src="checksum_finder/logo.webp" alt="Checksum Finder" width="256">
  </a>
</p>

# Checksum Finder

**Find files by their contents, not just their names.**

Checksum Finder is a standalone, offline file discovery utility for locating files by MD5, SHA-1, SHA-256 or SHA-512, with live filesystem searches and a persistent SQLite catalogue.

Current release: **0.2.0**

Repository: <https://github.com/brunonlinespace/checksum-finder>

## Overview

Checksum Finder starts from a known checksum, a reference file, or ordinary filename and attribute criteria. A live search examines user-selected directories directly; a catalogue search retrieves previously indexed observations without reading the corresponding file contents again. Registered storage can remain searchable when disconnected.

The application provides a full-screen terminal interface, a numbered-menu fallback, a command-line interface and an optional graphical frontend, backed by the same search and catalogue engines. The graphical interface is implemented using some of my **[Pythoine](https://github.com/pythoine)** app concepts as visual reference. The full-screen terminal interface takes its visual inspiration from **[LinSpectacles](https://github.com/linspectacles) TUI**.

Checksum Finder is an independent brunonlinespace utility, not a LinSpectacles applet or a Suite Pythoine component.

## Highlights

- Automatic recognition of MD5, SHA-1, SHA-256 and SHA-512 hexadecimal digests.
- Live checksum search, reference-file matching, manual filename/wildcard/extension searches and combined attribute filters.
- Persistent, user-selected SQLite catalogue with multiple registered storage locations and incremental refresh.
- Single-pass calculation of selected checksum algorithms, bounded parallel hashing and configurable workers.
- Selective hashing or indexing by filename extension, including compound extensions such as `.tar.gz`.
- Cached offline discovery and explicit storage reassociation without mandatory reindexing.
- SHA-256 and size-based duplicate groups, with optional fresh verification and logical size summaries.
- Individual result inspection, checksum calculation, copy actions and explicit desktop opening.
- Search-result exports and independent whole-catalogue export, with automatic format-specific filename extensions.
- Database backup, restoration to a new path, integrity checking and compaction.
- Integrated, chapter-based user guide through **F1** and **Configuration → Help**, with browser-readable and Unix manual documentation also supplied.

## Data sources and acquisition

### Live search and checksum calculation

Live searches enumerate regular files within explicitly selected directories. Filename, extension, path, size and modification-date criteria can restrict the search without hashing file contents unnecessarily. Reference-file searches calculate SHA-256 for the reference and use its size to narrow candidates.

Checksum searches accept the following hexadecimal digest lengths:

| Algorithm | Characters |
| --- | ---: |
| MD5 | 32 |
| SHA-1 | 40 |
| SHA-256 | 64 |
| SHA-512 | 128 |

Hash calculation uses Python's `hashlib`, chunked reads and bounded parallel work. When several algorithms are requested for indexing, each file is read once and its data is supplied to the selected algorithms. File stability is checked during hashing; unreadable or unstable files may leave the search incomplete. Security-configured Python environments may restrict legacy algorithms.

A checksum is evidence of content identity, not proof of provenance, authenticity or trust. MD5 and SHA-1 are provided for legacy lookup, not security-sensitive integrity decisions. Reference-file matching and duplicate discovery use SHA-256 and size.

### Catalogue and refresh

The SQLite catalogue records registered paths, observed file attributes, available digests and observation timestamps. Registration alone does not index a location. Users explicitly run **Index / refresh**.

**Incremental refresh** reuses cached digests when the relevant attributes remain unchanged and calculates missing enabled digests. **Full checksum recalculation** reads eligible files again regardless of the cached values. Attribute equality is an optimisation, not a cryptographic guarantee.

| File-type scope | Acquisition |
| --- | --- |
| All files | Catalogue and hash all eligible files. |
| Selective hashing | Catalogue all eligible files; calculate checksums only for matching extensions. |
| Selective indexing | Add only matching file types; retain previously indexed nonmatching records. |

Extensions are matched case-insensitively by filename ending, not by parsing file formats. Existing out-of-scope records are not removed automatically. Observed changes invalidate stale digests; unavailable or incomplete scans must not be treated as evidence that a whole location was deleted.

Catalogue results represent earlier observations. Root availability does not independently verify each recorded file. A disconnected or identity-mismatched root may retain cached records. Reassociation is explicit and depends on the user confirming the intended storage location; there is no automatic hardware identity service.

### Duplicate discovery

Duplicate groups use stored SHA-256 and size, excluding records marked missing. Cached matches can include offline storage. Fresh verification checks accessible candidates and distinguishes changed or unreadable files. Reported logical sizes and redundant logical bytes are not guarantees of physical space or recoverable capacity; hard links, sparse files, compression and filesystem deduplication can affect storage use. No automatic duplicate removal is provided.

## Interface

### Terminal interface (protected baseline)

The full-screen interface follows a horizontal tab and split-pane arrangement. The left pane presents search results or operations; the right pane displays selected file details, an editable workspace or the last operation summary.

| Tab | Purpose |
| --- | --- |
| 1. Checksum | Search by a known digest, with automatic algorithm recognition. |
| 2. Manual | Filename, wildcard, extension and advanced attribute filters. |
| 3. Reference | Find copies of a reference file. |
| 4. Duplicates | Browse duplicate groups and their members. |
| 5. Catalogue | Register locations, index, export and administer the database. |
| 6. Configuration | Review/edit preferences, calculate checksums, read help and view About. |

**Enter** opens an operation in browsing mode and edits the selected field inside a workspace. **F5** submits the workspace. Finish a text edit with Enter before submitting. Search drafts and results are retained independently during the session.

<p align="center">
  <a href="https://github.com/brunonlinespace/checksum-finder">
    <img src="checksum_finder/screenshots/tui.png" alt="Checksum Finder TUI" width="400">
    </a>
</p>

### Graphical interface (optional)

Launch with `python3 main.py --gui` after installing PyQt6 in the Python environment used to run the application. Choose Checksum, Manual, Reference file or Duplicates in the search selector, enter the query and select Catalogue or Live. Filters exposes the existing shared search form. Use Search or F5 to submit. The results tree and file identity panel display cached and fresh observations distinctly. Catalogue operations are available in the Catalogue menu; exports of selected or complete results are under Search. View provides System, Light and Dark themes and the activity log. F1 opens the shared guide. The GUI runs one operation at a time in a separate process; on POSIX the Cancel button sends SIGINT, while Windows cancellation is not implemented.

See the [graphical quick-start guide](checksum_finder/docs/GUI-GUIDE.md) for the complete first-index workflow.

<p align="center">
  <a href="https://github.com/brunonlinespace/checksum-finder">
    <img src="checksum_finder/screenshots/gui.png" alt="Checksum Finder GUI" width="400">
    </a>
</p>

## Getting started

1. Launch the application and press **5** for Catalogue.
2. Select **Initialise database**, choose a new SQLite file path, submit with F5 and confirm.
3. Select **Register location**, enter a directory and optional label, then submit.
4. Select **Index / refresh**. Choose the location, incremental refresh, algorithms and file-type scope. Submit with F5.
5. Press **1** for Checksum, then **S** to edit criteria. Enter a digest, choose Catalogue mode, and submit with F5.

For a first test, use a small directory and the checksum of a file you know is present. To find the checksum by name, use tab 2 (Manual) and inspect a catalogue result. Press F1 for the detailed walkthrough.

## Useful keyboard shortcuts

| Command | Shortcut |
| --- | --- |
| Open integrated user guide | `F1` |
| Next / previous tab (browsing) | `Tab` / `Shift+Tab` |
| Select tab directly (browsing) | `1`–`6` |
| Select item or field | `Up` / `Down` |
| Open operation / edit field | `Enter` |
| Edit search criteria | `S` |
| Submit workspace | `F5` |
| Repeat search / open refresh | `R` |
| Verify selected file | `V` |
| Export results | `E` |
| Sort file results | `O` |
| Scroll details | `[` / `]` |
| Inspect search errors | `!` |
| Back / cancel edit | `Esc` |
| Interrupt active operation | `Ctrl+C` |
| Quit (browsing) | `Q` |

The context-specific footer is authoritative. Finish or cancel a text edit before opening help or switching tabs. In help, select a chapter and scroll using the arrow or page keys; Esc returns to the chapter list, and Esc again resumes the previous workspace or view.

## Export and database management

**Export catalogue** under Catalogue creates a file inventory independently of searches. CSV is the default, with JSON and TXT also available. All four digest fields are retained; uncalculated values are blank or null. Offline locations and missing records are included by default and can be excluded. Availability is checked at the registered root. Exports do not rehash files.

Search results additionally support algorithm-specific checksum manifests. Such manifests may contain cached digests and omit records without the selected digest; CSV and JSON retain more provenance. TXT uses one JSON record per line. Missing filename extensions are added according to format, conflicting extensions require correction, and existing destination files are not overwritten. Treat imported CSV cells as text.

Catalogue export is not a database backup. **Backup database** uses SQLite's backup mechanism; **Restore database** writes to a new destination without selecting it automatically. **Check database** and **Optimise database** operate on the selected catalogue.

## Read-only and scope boundaries

Checksum Finder does not alter, move, rename or remove the files being searched. Database, configuration and explicitly requested export operations write their own files. Removing a registered location removes its catalogue records, not its source files. Opening files is an explicit user action delegated to the operating system.

Acquisition skips symbolic links, reparse points and special files and excludes active catalogue/configuration paths. Filesystem race safeguards are best effort, not a security sandbox. Results and exports are memory-resident. The utility does not inspect archive members, automatically monitor storage, import certificates, or restore file contents from the index. Its search and indexing engines do not require network access.

## Running from source

Runtime requirements:

- Python 3.10 or later, with SQLite and `hashlib` support.
- A compatible interactive curses terminal for the full-screen interface (minimum 60 columns × 12 rows). Linux is the tested runtime; Windows may need optional `windows-curses` for full-screen operation.
- Optional PyQt6 for `--gui` only.
- Optional native desktop and clipboard helpers for opening files and copying values.

Extract the source ZIP before launching. Run from its root directory:

```bash
python3 main.py
```

On Windows, use `py main.py` or an appropriate Python command. The supplied `Checksum Finder.desktop` (Linux) and `Checksum Finder.cmd` (Windows) launchers can be opened from a file manager where supported; keep them alongside `main.py`. Linux desktop launchers may require trust or executable permission. The fallback can be selected explicitly with `python3 main.py --terminal`.

### Command-line examples

```bash
python3 main.py --version
python3 main.py --help
python3 main.py search --root ~/Downloads --name release
python3 main.py catalogue search --checksum YOUR_HEX_DIGEST
python3 main.py hash example.zip --algorithm all
python3 main.py catalogue export --export ~/catalogue.csv
```

`YOUR_HEX_DIGEST` is a placeholder for a complete supported digest. Catalogue commands require a selected database. See the guide for registration, indexing and configuration commands.

## Documentation

- Integrated help: **F1** or **Configuration → Help**; numbered-menu option 14.
- [User guide (HTML)](checksum_finder/docs/User-Guide.html) — open locally in a browser.
- [User guide (Markdown)](checksum_finder/docs/User-Guide.md) — step-by-step workflows and troubleshooting.
- [Plain-text manual](checksum_finder/docs/Manual.txt) and [Unix manpage](checksum_finder/docs/checksum-finder.1).

```bash
python3 main.py --guide
man -l checksum_finder/docs/checksum-finder.1
```

## Source layout

```text
checksum-finder/
├── README.md
├── LICENSE
├── main.py
├── Checksum Finder.desktop
├── Checksum Finder.cmd
└── checksum_finder/
    ├── __init__.py
    ├── actions.py
    ├── catalogue.py
    ├── cli.py
    ├── config.py
    ├── duplicates.py
    ├── exports.py
    ├── filetypes.py
    ├── hashing.py
    ├── help_content.py
    ├── logo.webp
    ├── search.py
    ├── terminal.py
    ├── tui.py
    ├── workspace.py
    ├── gui/
    ├── docs/
    ├── tests/
    └── SOURCE_MANIFEST.sha256
```

`main.py` is the direct source entrypoint. The package contains the shared search and catalogue engines, interface modules, documentation, artwork and automated tests. `SOURCE_MANIFEST.sha256` lists source-root-relative file checksums, excluding itself.

## Configuration

| Platform | Configuration file |
| --- | --- |
| Linux | `~/.config/brunonlinespace/checksum-finder/config.json` (respects `XDG_CONFIG_HOME`) |
| Windows | `%APPDATA%/brunonlinespace/checksum-finder/config.json` |

The database remains at its user-selected path. Preferences cover search roots, worker count, recursion, case sensitivity, exclusions, result ordering, indexing algorithms and file-type scope. The older `sha-finder` configuration is imported when the renamed configuration is absent; the original is preserved. Existing schema-2 catalogues require no migration for 0.2.0. GUI-only window geometry, splitter, theme and dock state are stored in `gui.conf` alongside `config.json`. The TUI does not read this file.

## Scope and validation

Version 0.2.0 adds the optional graphical frontend without changing the protected 0.1.1 TUI implementation or the shared engines. Native Qt execution was not validated in the release environment; treat the GUI as a candidate for testing. See [validation notes](checksum_finder/docs/VALIDATION.md) for tested behaviour and outstanding native-platform checks. Native Windows, physical removable-media behaviour and desktop activation remain subject to native validation.

## License

GNU General Public License v3.0 or later. See [`LICENSE`](LICENSE).

Copyright @ 2026 Bruno G. Machado ([brunonlinespace](https://github.com/brunonlinespace)).

## Links

- Repository: <https://github.com/brunonlinespace/checksum-finder>
- Issues: <https://github.com/brunonlinespace/checksum-finder/issues>
- Publisher: <https://github.com/brunonlinespace>
- Suite Pythoine: <https://github.com/pythoine>
- LinSpectacles: <https://github.com/linspectacles>
