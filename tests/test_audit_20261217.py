"""Stale wording found by the Dec 17, 2026 audit must not come back."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_readme_does_not_promise_installers_for_a_future_release():
    assert "from the next release on" not in (ROOT / "README.md").read_text(encoding="utf-8")


def test_about_does_not_say_the_github_project_kept_its_old_name():
    src = (ROOT / "teksql" / "gui" / "pages.py").read_text(encoding="utf-8")
    assert "keeps its old name" not in src
    assert "The GitHub project is now" in src
