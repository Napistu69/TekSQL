<p align="center"><img src="assets/icon.png" width="128" alt="TekSQL logo: a gold database with an ember-red magnifying glass"></p>

# TekSQL

**Version 0.3.0** · MIT licence · Windows · formerly **TekTribe Oracle Viewer**

TekSQL is a free Windows app that **searches your local Chroma SQLite databases**: the Oracle corpus, agent memory
databases, and any other Chroma database on your PC. Type a word and see every passage that contains it, read the
whole passage, and copy it. No one has to run a search for you.

A Chroma database is usually one file named `chroma.sqlite3`. If it holds the usual two Oracle collections, TekSQL
shows them like this:

- **Oracle corpus** (`akashic_records`): the written library, cut into passages ("chunks").
- **Agent memory** (`agent_memory`): what the agents have noted down.

Any other collection is shown under its real name.

> **New name, same app.** This started as *TekTribe Oracle Viewer*. In 0.2.0 it moved to the new TekTribe glass look
> and got the short Tek-name **TekSQL**. The GitHub repository is now `Napistu69/TekSQL`; the old
> `Napistu69/TekTribe-Oracle-Viewer` address redirects there, so old links still work.

**TekSQL only ever reads.** It cannot change, repair or delete anything in your database. A test checks that the
file is byte-for-byte identical after use.

![TekSQL showing a search](docs/shots/wide.png)

*(The screenshots use invented sample text, not a real Oracle.)*

## What it does
- **Opens any local Chroma database**, read-only. Pick the file yourself, or let TekSQL look through a folder for you.
- **Searches words** in every passage: all words, any word, or an exact phrase. Results update as you type.
- **Filters** on the fields the database really has (title, file name, status, class, source and so on). Stack several.
- **Highlighted excerpts** in the results, the whole passage beside them, and every field the database keeps about it.
- **Copies** the passage, the passage with its details, or its file path.
- **Browses** page by page with no search at all.
- **Settings** (search behaviour, databases, the glass look) and an **About** screen with GitHub and overseer.ae links.
- **Sharp on 4K screens.** At the biggest text sizes, rows wrap onto new lines and long labels use short words
  instead of overlapping or getting cut.

| Narrow window: results above the passage | Large text (28 pt, 200%) |
|---|---|
| ![Narrow window](docs/shots/narrow.png) | ![Large text](docs/shots/large-text.png) |

## Install
**Windows, two ways** (on the [Releases page](https://github.com/Napistu69/TekSQL/releases), from the next release on):
- **Installer (recommended):** `TekSQL-<version>-win64-setup.exe`. Installs for you only, no admin rights needed. A newer
  version installs over the old one in the same place, so your Start-menu and desktop shortcuts keep working.
- **Portable:** `TekSQL-<version>-win64-portable.zip`. Unzip it anywhere and double-click **`TekSQL.exe`** in the `TekSQL`
  folder. Keep the folder together.
- **`SHA256SUMS.txt`** lists the checksum of both files, so you can check a download is complete and unchanged.

(0.2.0 and earlier shipped only as `TekSQL-<version>-win64.zip`.) The licence files `LICENSE` and `NOTICE` are beside
`TekSQL.exe`. The exe isn't code-signed, so Windows SmartScreen may say
"unknown publisher": choose *More info*, then *Run anyway*.

**Or run it from the source** (Python 3.12 or newer from python.org):

```
pip install -r requirements.txt
python app.py
```

## Use it
1. **Open your database.** The first time you will see two buttons. **Open database…** lets you pick the file
   yourself (usually named `chroma.sqlite3`). **Find database in folder…** looks through a folder you choose,
   including folders inside it, and opens the database it finds. If it finds several, it shows a list so you can
   pick one (path, collection names and counts, last modified). You can stop the search at any time. The last few
   databases you opened stay under **Recent databases** (also listed in Settings). Next time TekSQL reopens the
   last one by itself.
2. **Pick where to look.** The first drop-down lists every collection, with how many passages each holds.
3. **Search.** Type one or more words. Results update as you type (after a short pause, and once you have typed at
   least three letters). Press **Enter** to search at once, including shorter words. You can turn live search off
   in Settings.
   - **all words** (default): the passage must contain every word. **any word**: at least one. **exact phrase**: the
     words together, in order.
   - Part of a word counts: `myk` finds `Mykes`. Capitals don't matter. Accents are kept as written.
   - Put a phrase in "quotes" to keep it together.
4. **Narrow it down.** Click **+ Add filter**, pick a field and a value. You can stack several. **is** means the
   whole value; **contains** means part of it.
5. **Read.** The results show an excerpt of each match with your words highlighted in gold. Click one (or use the up
   and down arrow keys) and the whole passage appears, with every field the database holds about it underneath. Tick
   **Monospace text** if you want the passage in a monospaced font so ASCII diagrams line up.
6. **Copy.** **Copy text** copies the passage. **Copy with details** adds its title, source and all fields.
   **Copy file path** copies where the passage came from.
7. **Browse with no search.** Leave the box empty and press Enter. Use **Previous** and **Next** (or Page Up and
   Page Down) to move through everything, oldest first, newest first, or best match first.

In a narrow window, the results stack above the passage.

### Keys
| | | | |
|---|---|---|---|
| Search `Enter` | Jump to the search box `Ctrl+F` | Open a database `Ctrl+O` | |
| Settings `Ctrl+,` | About `F1` | Move through results `↑` `↓` | Next / previous page `Page Down` / `Page Up` |

### If something goes wrong
TekSQL explains in plain words and nothing is harmed:

- *"I can't find that file"*: the file moved, or the drive isn't connected. Use **Open database…** or
  **Find database in folder…** again.
- *"not a Chroma one"*: you picked the wrong file. Ordinary SQLite files are skipped when TekSQL looks inside a folder.
- *Read-only snapshot*: another program (a running Chroma) was using the file, so TekSQL opened a frozen copy in
  place. It still never writes. The newest changes may not show; close the other program and reopen.

## Settings and the look
Settings (`Ctrl+,`) has four parts: **General** (live search, results per page, monospaced text, remember the
window), **Database** (change the database, reopen the last one on start, recent databases), **Appearance** (the
TekTribe glass themes, starting with Ember and Jungle, plus text size, interface scale and your own colours) and
**Updates**.

| Settings | About |
|---|---|
| ![Settings](docs/shots/settings.png) | ![About](docs/shots/about.png) |

**Your old settings:** TekSQL keeps its settings in `%APPDATA%\TekTribe\TekSQL`. The first time it starts it reads
your Oracle Viewer settings once (last database, recent databases, search choices, and the text font, size and
scale) and never changes the old file. The old colour theme isn't carried over; TekSQL starts in Ember,
and you can pick another look in Settings → Appearance.

**About** (`F1`) shows the version, the old name, the licence, which database is open, where settings are stored,
and links to the project on GitHub and to [overseer.ae](https://overseer.ae). **Copy details** puts it all on the
clipboard for a bug report.

## Updates and privacy
TekSQL has no telemetry and no account. It only goes online when you press **Check for updates** (in About or
Settings), or if you switch on the start-up check (off by default). Then it asks GitHub one question: what is the
newest release? Nothing about you or your databases is sent. A test checks that no other file touches the network.

## Not in this version
- **Search by meaning** (finding passages that are *about* an idea without sharing its words). Planned for later.
  Today it is word search only.
- Looking at ordinary SQLite tables that aren't Chroma databases.
- Editing, deleting or exporting. By design TekSQL is a viewer.

## Build it yourself (Windows)
Double-click `build_windows.bat` (or run `build_windows.ps1 -RunTests`). It builds in
`%USERPROFILE%\TekTribeTools\build-teksql` and refuses to run inside `C:\TekTribe` or a Proton Drive folder.
The result is a `TekSQL` folder with `TekSQL.exe` in it, and `LICENSE` and `NOTICE` beside it, plus in
`build-teksql\release` the installer, the portable zip and `SHA256SUMS.txt` (the installer needs Inno Setup 6 or 7;
add `-SkipInstaller` for the zip only).

## Run the tests
```
pip install -r requirements-build.txt
python -m pytest tests -q
```
They run without showing a window (offscreen). Among other things they check that the database file never changes,
that the old Oracle Viewer settings are read but never changed, that live search runs only after a pause, and that in
narrow windows and at 28 pt and 200% nothing overlaps or gets cut short (the database path above the search box is
the one place allowed to end in "…"; hover it to see the whole path).

The version lives in one place, `APP_VERSION` in `teksql/__init__.py`.

## Layout
```
app.py                    start-up (--diagnose [report.json] [--db PATH])
teksql/                   oracle_db.py (read-only Chroma layer), live_search.py, describe.py, settings.py,
                          config.py (settings folder and the one-time read of the old settings), updates.py
teksql/gui/               window.py (the main window), pages.py (search page, About, database picker),
                          settings_pages.py, parts.py, app.py
teksql/gui/theme/         the TekTribe glass kit (shared with TekGrab and TekPad)
tests/                    pytest: test_db, test_live_search, test_settings, test_gui, test_layout
assets/                   icon.svg (TekSQL's gold database and ember lens), icon.png, icon.ico, png/
docs/shots/               the screenshots above (made by tools/make_shots.py)
teksql.spec               PyInstaller: one folder, windowed, no UPX
```

## Open-source parts and licences
- **Windows and controls:** [Qt for Python (PySide6)](https://www.qt.io/qt-for-python), LGPL v3, used as a separate,
  unmodified library.
- **Reading the database:** SQLite, public domain, through Python's own `sqlite3` module.
- The full licence details are in the [NOTICE](NOTICE) file, which also goes next to `TekSQL.exe` in a release.

MIT licensed. Built for the TekTribe. [GitHub](https://github.com/Napistu69/TekSQL) · [overseer.ae](https://overseer.ae)
