# Checksum Finder 0.1.1 — Help presentation corrective

Exact parent: `checksum-finder-0.1.0-source.zip`, SHA-256 `a8207daa00544ef6144530d5ab6ef26634fd66e9b67bd5630de74e9b65be5b70`.

- Remove the chapter prefix at the help-content boundary; the menu supplies each number exactly once in both interfaces. The source Markdown retains its original chapter numbering.
- Use a wider help-only reading area beneath the existing tabs; restore the original application state on exit. Retain green headings, cyan accents, white body text and selected-row highlighting; support monochrome terminals through emphasis attributes.
- Preserve paragraph separation, indent numbered steps and code, render tables as labelled records with visible spacing, and distinguish headings, command examples and emphasis using terminal attributes. Wrap to the available reading width (maximum 100 characters) and preserve literal command spacing.
- Add Home/End and Page Up/Down navigation to the help reader and chapter list, retaining existing Enter/Esc behaviour and selected chapter. Reflow on resize.
- Keep all guide instructions and scope unchanged apart from version identification. No search, indexing, configuration, database, export, launcher or identity changes.

## 0.2.0 GUI candidate boundary

The optional `gui/` package supplies Qt presentation, forms over the existing `workspace` definitions, GUI-only settings and a JSON-lines process bridge. The existing CLI dispatcher, search functions, catalogue, hashing, duplicates, exports, actions and configuration remain the operational authorities; the bridge does not implement a second engine. The full-screen TUI, numbered menu, CLI and their shared workspace source are protected and unchanged from 0.1.1. `main.py` adds only explicit `--gui` routing, and version metadata advances. PyQt6 is lazy and optional. Repolina 0.1.4 is the visual reference only; no repository-specific acquisition or rendering code is transplanted. Its chrome colour values are retained in an independent Qt stylesheet.

The GUI runs one local process per operation; cancellation on POSIX uses SIGINT, and Windows cancellation is deferred. A single GUI operation is active at a time. Shared config.json and catalogue remain unchanged in schema; separate gui.conf stores appearance state. Any future change to protected engine or TUI implementation requires explicit approval. See GUI-GUIDE.md and VALIDATION.md for limitations.
