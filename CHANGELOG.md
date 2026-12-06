# Changelog

All notable changes to TekTribe Oracle Viewer. Versions follow [semantic versioning](https://semver.org/).

## [0.1.0] - 2026-12-05
First working version.

### Added
- Opens a local Chroma `chroma.sqlite3` **read-only**. Remembers the last database; "Open database…" file picker;
  "Open Overseer folder…" finds the standard database path for you.
- Plain-English messages when the file is missing, locked, damaged or not a Chroma database. A file that is locked
  by a running program opens as a read-only snapshot, and the screen says so.
- Pick a collection (the Oracle corpus `akashic_records`, the agent memory `agent_memory`, or all) with live counts.
- Word search over the chunk text: all words, any word or an exact phrase. Part of a word counts, capitals don't matter.
  Uses Chroma's own full-text index when present, with a plain scan as the fallback (same results).
- Filters on the metadata fields that really exist in the database (title, file name, status, class, source and so on),
  stackable. Browse page by page with no search at all.
- Result list with highlighted excerpts; detail pane with the whole chunk and every metadata field; copy text,
  copy with details, copy file path.
- Settings (font, size, UI scale, colour themes and custom colours, results per page, remember window, optional update
  check that is off by default) and an About screen with GitHub and overseer.ae links.
- 4K / DPI-aware scaling, same as the TekTribe Audio Converter.
- Logo: a magnifying glass with an emerald iris, hand-drawn as an SVG, with PNG and Windows `.ico` exports.
- Automated tests, including a check that the database file is byte-for-byte unchanged after use.

### Fixed during the first Windows check
- The Windows build script now copies LICENSE, CHANGELOG and README into the work folder, so the version and licence tests pass there.
- The arrow-key GUI test now waits for Windows to deliver generated key events (the app itself was already fine).

### Not yet
- Search by meaning (vector search). Planned for a later version.
