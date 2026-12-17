# Checksum Finder 0.2.0 — User Guide

**Find files by their contents, not just their names.**

For Linux and Windows · Full-screen terminal interface, numbered-menu fallback and command line · December 2026

This guide describes the protected 0.1.1 terminal interface retained in 0.2.0. It is not a specification for future features. Examples use Linux paths and `python3`; on Windows use `py` and your own paths.

**Help inside the application:** press F1 while browsing or editing a workspace, or use Configuration → Help. Select a chapter, scroll with arrows or Page Up/Down, and press Esc to return to the chapter list, then Esc again to resume. The numbered menu has option 14 (Help). `python3 main.py --guide` prints this guide.

## 1. Start here: what do you want to do?

| I want to… | Go to | What to do |
|---|---|---|
| Find a file using a known checksum | **1 Checksum** | S, enter checksum, choose Catalogue or Live, F5 |
| Find a file whose name I know | **2 Manual** | S, choose search type and term, F5 |
| Find copies of a file I already have | **3 Reference** | S, enter reference file path, F5 |
| Find duplicate files across my index | **4 Duplicates** | S, choose locations, F5 |
| Create, populate or refresh my index | **5 Catalogue** | Select the appropriate operation, Enter, edit fields, F5 |
| Export my entire file inventory | **5 Catalogue** | Export catalogue, choose destination, F5 |
| Calculate a checksum for one file | **6 Configuration** | Calculate checksums, enter file path, choose algorithm, F5 |
| Read the help | **F1** or **6 Configuration → Help** | Select a chapter and scroll; Esc returns |
| Change default hashing or search settings | **6 Configuration** | Edit preferences, F5 to save |

**The golden rule:** in browsing mode, Enter opens an operation or the selected file's actions. Inside a workspace, Enter edits the selected field; F5 executes the entire operation. You can also move to the final action row and press Enter.

## 2. Launch and navigate

Extract the ZIP before running the application. Double-click `Checksum Finder.desktop` on Linux or `Checksum Finder.cmd` on Windows. Keep the launcher alongside `main.py`. Some Linux file managers require Allow Launching or marking the desktop file executable/trusted; others may not support portable launchers.

Alternatively, open a terminal in the extracted directory:

```sh
python3 main.py
```

Python 3.10 or newer is required. The full-screen interface needs a compatible interactive curses terminal (minimum 60 columns × 12 rows; a larger window is more comfortable). Windows may need optional `windows-curses` for full-screen operation; the numbered-menu interface works without it. If full-screen startup is unavailable, the application falls back to that menu. You can explicitly request it with `python3 main.py --terminal`.

### Understand the screen

```text
 [1] Checksum [2] Manual [3] Reference [4] Duplicates
 [5] Catalogue [6] Configuration
 --------------------------------------------------------
 Results / operations       | File details / workspace
                            |
 > selected item            | Selected file properties,
   another item             | editable form or last
   another item             | operation summary
                            |
 --------------------------------------------------------
 Status / notices           | Keyboard shortcuts
```

The highlighted row is cyan. The selected tab is white. Green labels and dividers frame the interface. The left pane is for browsing results or selecting operations. The right pane shows details, an editable workspace, or the most recent operation summary. It is not a separate page requiring mouse navigation.

### Three keyboard contexts

| Key | Browsing results / menus | Editing a workspace | Editing a text field |
|---|---|---|---|
| F1 | Open help | Open help | Finish or cancel text edit first |
| Up / Down | Select row | Select field | — |
| Enter | Open operation / file actions | Edit field or run action | Accept value |
| F5 | Run search on tabs 1–4 | Submit whole workspace | Accept text first with Enter |
| Esc | Return from duplicate members | Leave workspace | Discard current text edit |
| Left | — | Leave workspace | Move cursor |
| Right | Open search or operation | — | Move cursor |
| Ctrl+U | — | — | Clear text |
| 1–6 / Tab / Shift+Tab | Switch tabs | Leave workspace first | Not tab navigation |
| Q | Quit | Leave workspace first | Ordinary text character |

In choice lists, use Up/Down and Enter. In a multi-selection list, Enter toggles the highlighted checkbox; select **Done** to accept the selection. For locations, no selected labels means all registered locations. For algorithms, select at least one. Directory lists use **Add value**, **Remove: …**, and **Done**.

Other browsing shortcuts: **S** opens search criteria; **R** repeats the last submitted search (in Catalogue, opens indexing); **V** verifies the selected file; **E** exports displayed results; **O** sorts file results; **!** shows search errors; **[** and **]** scroll the right-hand details; Page Up/Down and Home/End navigate long lists. Ctrl+C interrupts a long operation. Esc is for leaving forms or cancelling edits, not stopping an active scan.

Search drafts and results are retained per tab during the session. After changing a preference, existing drafts may still use the old setting; inspect them before submitting.

## 3. Your first indexed search — complete walkthrough

Allow a few minutes for a first test with a small directory. The catalogue database is an inventory, not a folder containing copies of your files.

For a reproducible Linux example, create a new empty test directory in your home folder using your file manager, or use these commands from a shell (choose a different name if the directory already exists):

```sh
mkdir ~/checksum-demo
printf abc > ~/checksum-demo/original.txt
cp ~/checksum-demo/original.txt ~/checksum-demo/renamed.txt
```

These two files contain the same three bytes, so their SHA-256 is `ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad`. Using your own files works just as well; the expected digest will differ.

### Step A — Initialise a database (once)

1. Press **5** (Catalogue).
2. Highlight **Initialise database**, then Enter.
3. Select **New database path**, Enter, type `~/checksum-demo.sqlite`, Enter.
4. Press **F5**. Confirm creation using the choice list.
5. Read the operation summary. The new database is now selected and its path is remembered in preferences.

Use a new filename in an existing directory. If you already have a catalogue you want to use, select **Select database** instead. This example selects a new database; you can switch back to your existing one later without deleting either.

### Step B — Register a directory

1. In Catalogue, select **Register location**, Enter.
2. Enter `~/checksum-demo` in **Directory path**.
3. Enter `Demo` in **Label (optional)**.
4. F5 to register it.

Registration remembers where the files live. It does not calculate checksums. The location must exist, and it cannot overlap another registered root in this database.

### Step C — Index it

1. Select **Index / refresh**, Enter.
2. **Storage locations:** leave the selection empty for all, or select Demo and Done.
3. **Refresh method:** Incremental refresh.
4. **Indexing algorithms:** keep all four selected.
5. **File-type scope:** All files.
6. Press F5 and wait for the operation summary.

For the two-file example, expect two examined and hashed files, assuming nothing else is in the folder. Select **Catalogue information** and Enter to see record counts and algorithm coverage. Press `]` to scroll the summary if needed.

### Step D — Find a file by checksum

1. Esc if you are still editing a workspace. Press **1**, then **S**.
2. Select **Checksum**, Enter, paste the 64-character digest above, then Enter to accept it. The application recognises SHA-256 automatically.
3. Set **Search mode** to Catalogue. Leave **Storage locations** empty (all) or select Demo. Leave **Include missing records** as No.
4. F5 to search.
5. Two results should appear: `original.txt` and `renamed.txt`. Use Up/Down to inspect them. The right pane includes the stored path, size and checksums; `]` scrolls further down.

You have now found files using only their contents, without scanning the disk again. Select either result and press V to freshly calculate its checksums; this updates the displayed result, not the database.

### Step E — Export the entire catalogue

Press 5, select **Export catalogue**, Enter. Keep **Format: CSV**, all locations, **Include offline locations: Yes**, and **Include missing records: Yes**. Enter `~/checksum-demo-inventory` as **Destination file** and F5. The application creates `~/checksum-demo-inventory.csv` automatically, provided it does not already exist. No rehashing is needed.

## 4. Choose the right search mode

| | Live | Catalogue |
|---|---|---|
| Database required | No | Yes |
| Source of results | Current directory traversal | Previously indexed records |
| Known-checksum search | Reads eligible file contents | Looks up cached digest |
| Manual name search | Reads names/attributes, not contents | Looks up indexed names/attributes |
| Disconnected storage | Cannot search it | Can find last recorded paths |
| Newly created files | Can find them now | Refresh first |

For repeated searches of the same archive, use Catalogue. For a newly connected or unindexed directory, use Live. A reference-file search needs the reference file itself to be accessible in either mode because it computes its SHA-256 and size first.

In Live mode, set **Directories** (Add value, enter path, Done), **Recursive**, and optional **File extensions (blank = all)**. Blank directories use configured default search directories; if there are none, enter at least one. Catalogue mode instead offers registered **Storage locations** and **Include missing records**. Switching modes changes the visible fields.

## 5. Search recipes

### Known checksum — tab 1

Press S, enter the full hexadecimal digest, choose mode and location, F5. Whitespace around the value in the TUI is trimmed; do not paste a filename or the entire output line from a checksum program.

| Algorithm | Hex characters | Role |
|---|---:|---|
| MD5 | 32 | Legacy discovery |
| SHA-1 | 40 | Legacy discovery |
| SHA-256 | 64 | Default for reference and duplicate matching |
| SHA-512 | 128 | Additional content identification |

Uppercase hexadecimal is accepted. MD5 and SHA-1 collisions are feasible: a match is not secure proof of identity. For important verification, prefer a trusted SHA-256/SHA-512 digest and freshly calculate it.

### Name or attributes — tab 2

Press S and choose **Search type**. For Partial name, enter `Beespector`; for Exact name, enter `main.py`; for Wildcard, use `*-source.zip`; for Extension, enter `.pdf` (the ordinary extension filter matches the final suffix only). Use a wildcard such as `*.tar.gz` for a compound extension.

Choose **Advanced filters** to combine a checksum, filename contains, wildcard, extension, exact bytes, minimum/maximum bytes, modification dates or path contains. Leave unused fields blank. All filled criteria must match (AND). Sizes are in bytes, not MB. Date inputs use `YYYY-MM-DD` and inclusive local-calendar boundaries. Set case sensitivity if needed. An entirely blank advanced catalogue search lists eligible indexed records, but the dedicated catalogue export is preferable for exporting everything.

### Reference file — tab 3

Press S, enter the path of a local accessible file, choose Live or Catalogue, then F5. All candidates are matched by SHA-256 and size. Renaming the file does not change its content digest. A catalogue reference search does not require the reference itself to be indexed.

### Duplicate groups — tab 4

Press S, choose locations (empty = all), select group order (copies, sha, size, total) and optionally **Freshly verify candidates**. F5 displays groups of matching SHA-256 and size. Enter opens members; Esc returns to groups. V on a member refreshes that displayed result, not the parent group's snapshot. Missing records are excluded; offline cached observations may appear. Fresh candidate verification checks accessible members and reports unavailable or changed ones.

Logical/redundant logical bytes are not a promise of recoverable disk space. Hard links, compression, sparse files and filesystem deduplication can differ. Checksum Finder never deletes duplicate files.

## 6. Indexing: choose what to calculate

### Refresh method

- **Incremental refresh** is the everyday choice. It discovers new and changed files, fills missing enabled checksums and reuses eligible cached values when filesystem identity and attributes match.
- **Full checksum recalculation** (the CLI calls this `--force`) reads every eligible file again. Use it when you need fresh checksums for all eligible files, not merely a cache refresh. It still respects the selected scope and exclusion rules.

A cache hit is not cryptographic evidence that a file is unchanged. Metadata checks are a performance optimisation. All selected algorithms are fed from one chunked file read; four digests cost more CPU and catalogue space, not four disk reads.

### File-type scope

| Choice | New catalogue entries | Checksums calculated |
|---|---|---|
| All files | All eligible regular files | All eligible files |
| Selective hashing | All eligible regular files | Matching extensions only |
| Selective indexing | Matching extensions only | Matching extensions only |

Example: for a software release archive, select **Selective hashing** and enter `.zip,.exe,.AppImage,.tar.gz` under Extensions. You can still find other files by name, but new out-of-scope files have no digest. To add only those archive formats to a new catalogue, select Selective indexing instead. This does not remove previously indexed nonmatching records. If you need a strictly limited inventory, initialise a separate new database, register the directory there and index only the desired extensions; you can select your original database again afterwards.

File-type matching is case-insensitive and based on filename endings, not file contents. Compound suffixes are supported in this scope field. Existing out-of-scope records are retained; observed metadata may be refreshed without hashing. Unchanged cached digests may remain, but known changes invalidate stale values. Unobserved out-of-scope paths are not newly declared missing merely because of a filter. Selective indexing is not a way to purge the catalogue.

Under **6 Configuration → Edit preferences**, save default algorithms, scope and extensions with F5. A selection made in Index / refresh applies only to that run. Keep SHA-256 enabled if you use Reference or Duplicates with the catalogue. Indexing is recursive regardless of the live-search recursion preference.

### Read the progress and summary

| Counter | Meaning |
|---|---|
| Examined | Files considered by the indexing operation |
| Hashed | Files whose selected digests were calculated |
| Reused | Files whose eligible cached values were reused |
| Not hashed | Observed out-of-scope files not hashed on this run; may already have cached digests |
| Skipped | New out-of-scope paths not catalogued during selective indexing |
| Errors | Inaccessible, unstable or otherwise failed observations |

Progress is reported when counts become available, not as a guaranteed percentage. Large files or slow drives may take time before the next update. Ctrl+C interrupts the active operation; its active transaction rolls back, while earlier successfully committed locations may remain indexed. Refresh again to finish. Read the retained operation summary rather than assuming completion.

## 7. Read results correctly

| Status / field | What it means | What to do |
|---|---|---|
| Freshly verified | Contents read during this operation | Use the newly calculated digest |
| Cached checksum | Digest from a prior index observation | V for fresh verification, or refresh index |
| Not hashed / Not calculated | No digest recorded for that algorithm | Enable algorithm and relevant scope, refresh |
| Missing | Path not found in a covering scan | Include missing records only for historical discovery |
| Uncertain | Scan could not confidently establish current state | Reconnect/check permissions and refresh |
| Location unavailable / identity mismatch | Registered directory cannot be safely treated as current | Inspect Storage locations; reconnect explicitly if appropriate |

Availability in catalogue results describes the registered root, not whether every individual file still exists. A successful root check is not a file verification. `Last hashed` and `Modified (UTC)` are distinct timestamps.

Enter on a selected file offers Properties, Calculate / verify checksums, Find other copies, Copy full path, Copy checksum, Open file, Open containing folder and Export this result. Copy checksum prompts for the algorithm; optional desktop clipboard helpers may be absent, in which case the value is displayed. To see a long digest, use the property dialog or `]` to scroll details. Opening files/folders uses native desktop facilities and requires explicit selection.

If verification reports a changed checksum, refresh that file's registered location to update the persistent catalogue. Verification alone does not write the new checksum back into the database. A search may return matches and still be incomplete: use `!` to inspect errors. In particular, missing algorithm coverage means that zero matches is not proof of absence.

## 8. Catalogue and database operations

The database is a SQLite file at a location you choose. The registered paths and digest records are stored there; files themselves are not copied into it. The application opens one selected catalogue at a time.

| Catalogue operation | Purpose |
|---|---|
| Storage locations | Inspect labels, paths, current availability and last scan |
| Register location | Add accessible directory; does not index |
| Remove registration | Remove that location and its cached records; source files untouched |
| Reconnect location | Explicitly reassociate the registration with its intended directory |
| Index / refresh | Build or update records and checksums |
| Catalogue information | Inspect database identity and algorithm coverage |
| Export catalogue | Portable inventory in CSV, JSON or TXT |
| Initialise database | Create and select a new catalogue |
| Select database | Use an existing compatible database |
| Backup database | Consistent SQLite copy to a new destination |
| Restore database | Restore a backup to a new path, without selecting it |
| Check database | Check SQLite integrity/schema, not indexed file contents |
| Optimise database | Compact the catalogue using SQLite VACUUM |

### External drives

Register a folder while the drive is connected and index it. You can search or export the recorded inventory while the drive is unplugged. To reopen files or refresh checksums, reconnect the intended drive. If its mount path has changed, use **Reconnect location**, select the existing label, enter the new directory and confirm. The application does not automatically identify physical drives. If directory identity changes, old observations are retained as uncertain and a subsequent refresh recalculates eligible files. Confirm the actual drive yourself.

### Back up and restore

Select **Backup database**, enter a new path such as `~/catalogue-backup.sqlite`, F5. Use **Restore database** with that backup and a different new database path. Confirm, then explicitly **Select database** if you wish to use the restored copy. The database is not an archival copy of the source files. Keep independent backups of the files themselves. CSV is useful for analysis but is not a replacement for SQLite backup; this release has no CSV catalogue import.

## 9. Export what you need

**Whole inventory:** 5 → Export catalogue. Select CSV (default), JSON or TXT; choose locations, whether to include offline/missing records, and destination. F5. Blank location selection means all; both inclusion flags default to Yes. Works without rehashing and with drives disconnected. Empty inventories can be exported. The operation summary reports count and destination.

**Search results:** E from a results list exports that list. Enter → Export this result exports one selected file. Duplicate group exports can retain grouping in JSON. Search/duplicate exports also offer algorithm-specific checksum manifests. Manifests omit entries lacking the selected digest and may contain cached values, so they are not proof of fresh verification.

You do not have to type an extension: `inventory` becomes `inventory.csv` for CSV, `inventory.json` for JSON, `inventory.txt` for TXT, and checksum manifests get `.md5`, `.sha1`, `.sha256` or `.sha512`. Correct extensions are preserved. A conflicting suffix prompts for correction in interactive use; the CLI reports the suggested filename. Destinations must be new files in existing directories. Existing files are never overwritten.

The inventory includes filename, path, size (bytes), modification timestamp, sha256, md5, sha1, sha512, location, status, last_hashed and availability. Unknown digests are blank in CSV and null in JSON. TXT is one JSON record per line. Import CSV filenames, paths and checksums as text in spreadsheet software to preserve their exact values and avoid interpreting literal filenames as formulas.

## 10. Configuration and upgrades

| Setting | Default / meaning |
|---|---|
| Hashing workers | 4; range 1–16. More is not always faster on a mechanical drive |
| Default search directories | Empty; applies to live search when no directory is supplied |
| Recursive searches | Yes; live searches only |
| Case sensitive | No |
| Exclusion patterns | Empty; apply to indexing and live search |
| Result order | path (also name, size, date) |
| Indexing algorithms | All four |
| File-type scope | All files |
| Extensions | Empty |

Settings live in `~/.config/brunonlinespace/checksum-finder/config.json` on Linux (or `$XDG_CONFIG_HOME/brunonlinespace/checksum-finder/config.json` when set) and `%APPDATA%\brunonlinespace\checksum-finder\config.json` on Windows (fallback `~/AppData/Roaming`). The selected database path and UUID are stored here. The database itself is separate.

0.0.9 imports the old `sha-finder` preferences only if the new configuration is absent. The old file remains intact and is not synchronised with subsequent edits. Earlier schema-1 (SHA-256-only) catalogues are readable; the first writable connection backs up the old schema beside the database and adds nullable algorithm columns. Refresh to fill missing digests. Older app versions cannot read the upgraded schema; use the pre-migration backup in the older version. No further schema migration is required for a 0.0.8 catalogue.

## 11. Troubleshooting

| Symptom | Likely reason / remedy |
|---|---|
| F5 does nothing while entering text | Enter accepts the text first; F5 submits the form. Alternatively select its final action row and Enter. |
| Number keys type characters instead of switching tabs | Finish the text edit, Esc out of the workspace, then switch tabs. |
| Cannot see a complete SHA-512 digest | Scroll the right pane with `]`, use Properties or Copy checksum. |
| No database configured | Initialise a new database or Select an existing one under Catalogue. |
| Index is empty after registering a folder | Run Index / refresh; registration alone does not index. |
| Catalogue returns no matches | Verify mode, selected locations, missing-record flag and digest length. Refresh with relevant algorithm and file types enabled; inspect `!`. |
| Manual search finds file but no checksum | It may be unindexed, excluded from hashing or missing that algorithm. V calculates it now; refresh to store it. |
| New file not found in catalogue | Index is a snapshot. Run incremental refresh or search Live. |
| Catalogue sees a file but cannot open it | Root may be disconnected/replaced, or file moved since indexing. Check location and refresh. |
| Root identity mismatch | Verify actual storage, then Reconnect location if it is the intended directory. |
| Cannot register a subfolder | Overlapping roots are rejected; use an existing registered parent or a non-overlapping root. |
| Export already exists | Choose a different destination; no overwrite. Include a directory path if exporting elsewhere. |
| Database missing / wrong UUID | Select the intended existing database, or restore a backup. Do not initialise over it. |
| Terminal too small | Enlarge the window; minimum 60 × 12. |
| Desktop launcher blocked or curses unavailable | Run `python3 main.py --terminal` (or `py main.py --terminal` on Windows). |
| MD5 unavailable on a restricted system | Use supported algorithms; security policy may disable legacy algorithms. |
| Scan interrupted | Read the summary and refresh again; earlier locations may have committed. |

For script automation, exit code 0 means success (matches for searches), 1 means no matches/groups, 2 means error or incomplete search/scan, 130 means interrupted. Look at diagnostics as well as the exit code. The interactive application handles many operation errors in its status line.

## 12. Command-line quick reference

Run these from the extracted source directory. Replace example paths, labels and `DIGEST` with actual values. Use quotes around paths with spaces or shell wildcards.

```sh
# Help and version
python3 main.py --help
python3 main.py search --help
python3 main.py catalogue export --help
python3 main.py --version

# Create / select catalogue and register / index
python3 main.py db init --path ~/files.sqlite --yes
python3 main.py roots add ~/Downloads --label Downloads
python3 main.py index --all --progress
python3 main.py catalogue info

# Find by content or name
python3 main.py catalogue search --checksum DIGEST
python3 main.py search --root ~/Downloads --checksum DIGEST --progress
python3 main.py catalogue search --file ~/original.zip
python3 main.py catalogue search --name Beespector
python3 main.py search --root ~/Downloads --glob '*-source.zip' --details
python3 main.py hash ~/original.zip --algorithm all

# Selective indexing and live checksum search
python3 main.py index --all --file-scope 'Selective hashing' --file-types '.zip,.exe'
python3 main.py index --location Downloads --force
python3 main.py search --root ~/Downloads --checksum DIGEST --file-types '.zip,.tar.gz'

# Duplicate discovery and catalogue export
python3 main.py duplicates --location Downloads --order total
python3 main.py catalogue export --export ~/inventory
python3 main.py catalogue export --location Downloads --exclude-missing --exclude-offline --format json --export ~/downloads

# Maintenance
python3 main.py roots status
python3 main.py db backup --path ~/files-backup.sqlite
python3 main.py db check
python3 main.py config show
```

The accompanying `checksum-finder.1` manual provides the fuller command and option reference. View it on Unix with `man -l checksum_finder/docs/checksum-finder.1` from the extracted source root.

## 13. Scope and limitations

Checksum Finder is offline and non-destructive towards searched files. It does not inspect archive members, automatically monitor drives, delete duplicates, import Tree Verifier certificates, or restore source files from its index. It skips symbolic links, reparse points and special files; filesystem race protection is best effort, not a security sandbox. Results and exports are memory-resident. Native Windows behaviour, physical removable-drive testing, desktop activation and security-restricted hashing remain subject to native validation. The 0.0.9 validation report also records SQLite resource warnings for investigation; the 0.1.0 help and identity changes do not address these warnings.

**Documentation basis:** exact issued `checksum-finder-0.0.9-source.zip`, SHA-256 `8d36fb5eb246235e3067a484589c6bba4687c293601ad85d4359a16238d3b7be`. Search and catalogue behaviour retained in 0.1.0; integrated help and identity added.
