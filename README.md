<p align="center"><img src="docs/logo.png" width="128" alt="Oracle Viewer logo: a magnifying glass with an emerald iris"></p>

# TekTribe Oracle Viewer

A free Windows app for **looking inside your own Oracle database yourself**. Type a word, see every passage that contains it, read the whole passage, and copy it. No one has to run a search for you.

It opens a local Chroma database file (usually named `chroma.sqlite3`) and lets you search and browse every collection in it. If the file happens to hold the usual two Oracle collections, you will see them labelled like this:

- **Oracle corpus** (`akashic_records`): the written library, cut into passages ("chunks").
- **Agent memory** (`agent_memory`): what the agents have noted down.

Any other collection is shown under its real name.

Version **0.1.0**. MIT licensed.

**The app only ever reads.** It cannot change, repair or delete anything in your database. A test checks that the file is byte-for-byte identical after use.

![Oracle Viewer showing a search](docs/ui_preview.png)

*(The screenshots use invented sample text, not a real Oracle.)*

## Install

**Windows exe:** download `TekTribeOracleViewer.exe` from the [Releases page](https://github.com/Napistu69/TekTribe-Oracle-Viewer/releases) once version 0.1.0 is published, put it anywhere, and double-click it. There is no installer. Each release also has a `.sha256` file if you want to check the download:

```
certutil -hashfile TekTribeOracleViewer.exe SHA256
```

The exe is not code-signed, so Windows SmartScreen may say "unknown publisher". Choose *More info*, then *Run anyway*.

**Or run it from the source** (needs Python 3.12 or newer from python.org, with "tcl/tk" ticked):

```
pip install -r requirements.txt
python app.py
```

## Use it

1. **Open your database.** The first time you will see two buttons. **Open database…** lets you pick the file yourself (usually named `chroma.sqlite3`). **Find database in folder…** looks through a folder you choose — including folders inside it — and opens the database it finds. If it finds several, it shows a list so you can pick one (path, collection names and counts, last modified). The last few databases you opened stay under **Recent databases** (also listed in Settings). Next time the app reopens the last one by itself.
2. **Pick where to look.** The first drop-down lists every collection, with how many passages each holds. The usual Oracle names get a short friendly label; any other collection is shown as itself.
3. **Search.** Type one or more words. Results update as you type (after a short pause, and once you have typed at least three letters). Press **Enter** to search at once, including shorter words. You can turn live search off in Settings.
   - **all words** (default): the passage must contain every word. **any word**: at least one. **exact phrase**: the words together, in order.
   - Part of a word counts: `myk` finds `Mykes`. Capitals don't matter. Accents are kept as written.
   - Put a phrase in "quotes" to keep it together.
4. **Narrow it down.** Click **+ Add filter**, pick a field (for example `status`, `file_name`, `class`, `source`) and a value. The list only offers fields that exist in your database. You can stack several. **is** means the whole value; **contains** means part of it.
5. **Read.** The list on the left shows an excerpt of each match with your words highlighted. Click one (or use the up and down arrow keys) and the whole passage appears on the right, with every field the database holds about it underneath. Tick **Monospace text** on the detail pane (or in Settings) if you want the passage in a monospaced font so ASCII diagrams line up.
6. **Copy.** **Copy text** copies the passage. **Copy with details** adds its title, source and all fields. **Copy file path** copies where the passage came from.
7. **Browse with no search.** Leave the box empty and press Enter. Use **Previous** and **Next** (or Page Up and Page Down) to move through everything, oldest first, newest first, or best match first.

![Filters](docs/ui_filter.png)

Keyboard: `Enter` search, `Ctrl+F` jump to the search box, `Ctrl+O` open a database, `Ctrl+,` Settings, `F1` About.

### If something goes wrong
The app explains in plain words and nothing is harmed:

- *"I can't find that file"*: the file moved, or the drive isn't connected. Use **Open database…** or **Find database in folder…** again.
- *"This isn't a database file I understand"* / *"not a Chroma one"*: you picked the wrong file. Pick a Chroma `chroma.sqlite3` (or any `.sqlite3` that really is a Chroma database). Ordinary SQLite files are skipped when the app looks inside a folder.
- *Read-only snapshot*: another program (a running Chroma) was using the file, so the app opened a frozen copy-in-place. It still never writes. The newest changes may not show; close the other program and reopen.

## Settings, 4K and readability
Open **⚙ Settings** (or press `Ctrl+,`). Changes show live in the preview. **Apply** and **OK** re-skin the whole window with nothing lost.

![Settings window](docs/ui_settings.png)

- **UI scale.** The window follows your monitor's real DPI, so it is not tiny on a 4K screen. **Auto** reads the display; on a 3840 px wide screen still set to 100%, Auto steps up to 150%. Pick 100–200% to override.
- **Font and size**, 7–28 pt.
- **Colours.** Presets: *Emerald forest* (default), *Forest*, *Void*, *High contrast* and *Light*. You can also override text, accent, background and button colours. The window warns when a combination is hard to read.
- **Behaviour.** Which database to open, whether to reopen the last one on start, results per page (25 to 200), monospaced passage text, search-as-you-type, a list of recent databases, remember window size, and the update check.

![4K display at 150% scale](docs/ui_preview_4k.png)

![Light theme](docs/ui_light.png)

![Passage text in a monospaced font](docs/ui_mono.png)

**About** (`F1`) shows the version, the licence, which database is open, where settings are stored, and links to the project on GitHub and to [overseer.ae](https://overseer.ae).

### Updates and privacy
- No telemetry, no accounts, no ads. Your database and everything you search for stay on your PC.
- The only network code is in `oracle_viewer/updates.py`, and it runs only when you click **Check for updates** (or switch the startup check on, which is **off** by default). It asks GitHub for the newest release number and offers to open the page. It never downloads or installs anything. A test checks that no other file touches the network.
- Settings are saved in `%APPDATA%\TekTribe\OracleViewer\config.json` (not beside the exe, so nothing is written to your TekTribe folder). Delete it to start fresh.

## How it finds things
Chroma keeps everything in one SQLite file. Each passage is a row with its text and a list of named fields (title, file name, status and so on). Chroma also keeps a ready-made word index of the text. The app uses that index for words of three or more letters, which is why it stays fast, and falls back to a plain scan for shorter words or for a database that has no index. Both give the same answers (a test compares them).

## Not in this version
- **Search by meaning** (finding passages that are *about* an idea without sharing its words). That needs the local language model your Oracle uses; planned for a later version. Today it is word search only.
- Editing, deleting or exporting. By design the app is a viewer.

## Build it yourself (Windows)
1. Install Python 3.12+ from python.org, with tcl/tk ticked.
2. Run `build_windows.bat`. It builds in `%USERPROFILE%\TekTribeTools\build-oracle-viewer` and leaves this folder untouched.
3. The output is `...\dist\TekTribeOracleViewer.exe`.

## Run the tests
```
python -m unittest discover -s tests -v
```
GUI tests need a display (on Linux: `xvfb-run -a python -m unittest discover -s tests -v`) and skip themselves without one. The database tests build their own small sample database with the same tables as a real Chroma file. If a copy of a real Oracle database is on the computer (set `ORACLE_VIEWER_TEST_DB`), an extra smoke test runs against it, read-only.

The version lives in one place, `APP_VERSION` in `oracle_viewer/__init__.py`. The app, About, the update check and the exe's Windows version info all read it. To release: bump it, add a CHANGELOG entry, and push a matching `vX.Y.Z` tag. The GitHub workflow checks the tag against it, runs the tests and builds the exe.

## Layout
```
app.py                         entry point (--diagnose [report.json] [--db PATH])
oracle_viewer/                 oracle_db.py (read-only database layer), live_search.py, describe.py, gui.py,
                               dialogs.py (Settings, About, folder-scan progress and database picker),
                               widgets.py, theme.py, scaling.py, settings.py, updates.py, config.py
tests/                         test_db.py, test_gui.py, test_settings.py, test_live_search.py, make_fixture.py (sample database)
tools/                         make_icon.py (SVG to PNG and .ico), capture_preview.py (screenshots), version_info.py
assets/                        icon.svg (hand-drawn logo), icon.png, icon.ico, png/ (all sizes)
tektribe_oracle_viewer.spec    PyInstaller one-file, windowed, no UPX
```

MIT licensed. Built for the TekTribe.
