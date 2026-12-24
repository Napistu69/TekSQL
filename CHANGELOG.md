# Changelog

All notable changes to TekSQL (formerly TekTribe Oracle Viewer). Versions follow [semantic versioning](https://semver.org/).

## [0.3.2] - 2026-12-24
- Settings → Appearance: clicking a built-in theme preset now clears saved custom colour overrides so the chosen theme takes effect immediately.
- CI: upgraded GitHub Actions workflow steps off deprecated Node.js 20 majors.

## [0.3.1] - 2026-12-17
- About: the note under the old name said the GitHub project keeps its old name, but it was renamed to Napistu69/TekSQL. It now says so; links to the old name still lead there.
- README: the Installer and portable zip are on the Releases page now (it said "from the next release on").

## [0.3.0] - 2026-12-15
- Default theme is now called simply "Ember" (old "TekTribe Ember" settings still load as Ember).
- New "Jungle" theme: text #FFFFFF, accent #55FF00, background #00AA00, buttons #00FF7F.
- Every release now ships a Windows Installer (updates in place, keeps shortcuts), a portable zip and SHA256SUMS.txt.
- In-app GitHub link, update check and README point at the current repository, Napistu69/TekSQL.

## [0.2.0] - 2026-12-11
New name and new look: TekSQL, in the TekTribe glass style.

### Changed
- **New name: TekSQL.** The app, the window title, the exe (`TekSQL.exe`) and the Windows taskbar name now say
  TekSQL. The title shows "Tek" in the theme's gold and "SQL" in its ember red. About names the former name,
  TekTribe Oracle Viewer. The GitHub repository keeps its old name, `Napistu69/TekTribe-Oracle-Viewer`.
- **Glass look.** The windows are rebuilt with the TekTribe glass kit (PySide6 / Qt), the same look as TekGrab and
  TekPad: frosted panels over a warm gradient, with Settings inside the window. **TekTribe Ember** is the default
  theme, and you can pick other themes or your own colours in Settings → Appearance.
- **Warm icon.** A gold database with an ember-red magnifying glass replaces the old emerald-eyed magnifying glass.
- **Settings moved** to `%APPDATA%\TekTribe\TekSQL`. The first start reads the old Oracle Viewer settings once
  (last database, recent databases, search choices, text font, size and scale) and never changes the old file.
- **Big-text layout.** In a narrow window the results stack above the passage. At large text and high scale, long
  labels switch to short forms and rows wrap, so nothing overlaps or gets cut. Message boxes now fit inside the
  window at 28 pt and 200%.
- **Build.** The Windows build makes a `TekSQL` folder with `LICENSE` and `NOTICE` beside `TekSQL.exe`. The GitHub
  workflow now only runs the tests and builds; it can read the repository but never changes it or publishes a
  release.
- The screens now use Qt instead of tkinter and Pillow. SQLite, the database reader, still comes with Python.

### Kept
- Every Oracle Viewer 0.1.0 feature: read-only opening, Find database in folder with a progress window you can
  cancel and a picker, Recent databases, reopening the last database, plain-English messages, snapshot note,
  collections with counts, all / any / phrase matching, ordering, stackable filters, live search, paging, arrow
  keys, highlighted excerpts, the passage with all its fields, the three copy buttons, monospace text, results per
  page, remember window, the update check (off by default), About with Copy details, and the GitHub and
  overseer.ae links.

### Not yet
- Search by meaning (vector search). Planned for a later version.

## [0.1.0] - 2026-12-05
First working version.

### Added
- Opens a local Chroma database **read-only** (usually a file named `chroma.sqlite3`). Remembers the last database
  and the last five you opened (**Recent databases**). "Open database…" picks the file yourself. "Find database in
  folder…" looks through a folder you choose (including folders inside it, with a depth limit, skipping system and
  cache folders, with a progress window you can cancel) and opens a Chroma database it finds — or shows a picker
  (path, collection names and counts, last modified) if there are several. The first run is a short welcome with
  those two buttons; after that the last database reopens by itself.
- Plain-English messages when the file is missing, locked, damaged or not a Chroma database. A file that is locked
  by a running program opens as a read-only snapshot, and the screen says so.
- Pick a collection (shown under its real name, with a short friendly label for `akashic_records` and `agent_memory`)
  or all collections, with live counts.
- Word search over the chunk text: all words, any word or an exact phrase. Part of a word counts, capitals don't matter.
  Uses Chroma's own full-text index when present, with a plain scan as the fallback (same results). Results update as
  you type (after about 250 ms, and once you have typed at least three letters); Enter still searches at once,
  including shorter words. A Settings switch turns live search off.
- Filters on the metadata fields that really exist in the database (title, file name, status, class, source and so on),
  stackable. Browse page by page with no search at all.
- Result list with highlighted excerpts; detail pane with the whole chunk and every metadata field; copy text,
  copy with details, copy file path. A **Monospace text** toggle (on the detail pane and in Settings) shows the
  passage in a monospaced font so ASCII diagrams line up; the choice is remembered.
- Settings (font, size, UI scale, colour themes and custom colours, results per page, monospaced text, live search,
  recent databases, remember window, optional update check that is off by default) and an About screen with GitHub
  and overseer.ae links.
- 4K / DPI-aware scaling, same as the TekTribe Audio Converter.
- Logo: a magnifying glass with an emerald iris, hand-drawn as an SVG, with PNG and Windows `.ico` exports.
- Automated tests, including a check that the database file is byte-for-byte unchanged after use.

### Fixed during the first Windows check
- The Windows build script now copies LICENSE, CHANGELOG and README into the work folder, so the version and licence tests pass there.
- The arrow-key GUI test now waits for Windows to deliver generated key events (the app itself was already fine).

### Not yet
- Search by meaning (vector search). Planned for a later version.
