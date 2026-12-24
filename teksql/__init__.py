"""TekSQL: search and browse your local Oracle (Chroma) databases, read-only.

Formerly "TekTribe Oracle Viewer" (0.1.0). The GitHub repository is now Napistu69/TekSQL (the old address redirects).
No telemetry, no accounts. The only network code in the whole app lives in updates.py and runs only when you ask for
an update check (or switch the start-up check on in Settings).
"""

APP_NAME = "TekSQL"
APP_FORMER_NAME = "TekTribe Oracle Viewer"
APP_VERSION = "0.3.2"          # single source of truth: the exe resource and the build spec read this too
APP_USER_MODEL_ID = "TekTribe.TekSQL"     # Windows taskbar identity
APP_COPYRIGHT = "Copyright (c) 2026 TekTribe / Napištu"
APP_LICENSE = "MIT"

GITHUB_REPO = "Napistu69/TekSQL"
URL_GITHUB = f"https://github.com/{GITHUB_REPO}"
URL_RELEASES = f"{URL_GITHUB}/releases"
URL_OVERSEER = "https://overseer.ae"
URL_LATEST_API = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
