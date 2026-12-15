"""Release packaging: Windows Installer that updates in place, portable zip and SHA256SUMS.txt (audit 2026-12-15).
The installer itself is compiled and upgrade-tested under Wine with Inno Setup 6.7.4 and 7.1.1; these tests keep the
files that make it from drifting."""
import re
from pathlib import Path

from teksql import APP_USER_MODEL_ID

ROOT = Path(__file__).resolve().parents[1]
ISS = (ROOT / "packaging" / "teksql.iss").read_text(encoding="utf-8")
MAKE = (ROOT / "packaging" / "make_release.ps1").read_text(encoding="utf-8")
CI = (ROOT / ".github/workflows/build-windows.yml").read_text(encoding="utf-8")


def setting(name):
    m = re.search(rf"^{name}=(.*)$", ISS, re.M)
    assert m, name
    return m.group(1).strip()


def test_installer_keeps_one_identity_so_updates_install_in_place():
    assert setting("AppId") == "{{FD37F7A9-6F0A-4228-BCF9-83C50E26C349}"     # never change: updates find the old install by it
    assert setting("AppName") == "{#AppName}" and '#define AppName "TekSQL"' in ISS
    assert setting("DefaultDirName") == r"{localappdata}\Programs\{#AppName}"
    assert setting("PrivilegesRequired") == "lowest"                     # no admin rights needed


def test_update_clears_old_libraries_and_keeps_shortcuts():
    assert re.search(r'^\[InstallDelete\]\s*\n(;.*\n)*Type: filesandordirs; Name: "\{app\}\\_internal"', ISS, re.M)
    assert f'AppUserModelID: "{APP_USER_MODEL_ID}"' in ISS                # Start-menu shortcut = the taskbar identity
    assert ISS.count("AppUserModelID:") == 2                               # Start menu + optional desktop shortcut


def test_release_file_names():
    assert setting("OutputBaseFilename") == "{#AppName}-{#AppVersion}-win64-setup"
    assert '"$Name-$Version-win64-portable.zip"' in MAKE
    assert "SHA256SUMS.txt" in MAKE and "Get-FileHash" in MAKE
    assert (ROOT / "packaging" / setting("SetupIconFile").replace("\\", "/")).resolve().is_file()


def test_ci_builds_the_installer_zip_and_checksums_without_publishing():
    assert "packaging/make_release.ps1" in CI and "choco install innosetup" in CI
    for f in ("release/*-win64-setup.exe", "release/*-win64-portable.zip", "release/SHA256SUMS.txt"):
        assert f in CI, f
    assert "contents: read" in CI and "action-gh-release" not in CI         # releases stay hand-published


def test_build_never_writes_into_tektribe_or_proton_drive():
    assert "C:\\TekTribe" in MAKE and "proton ?drive" in MAKE
