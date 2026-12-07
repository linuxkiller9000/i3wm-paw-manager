"""Shared test helpers.

Every test works on a copy of a fixture in a temporary directory. Nothing in
this suite ever reads or writes the real ``~/.config``; that is a hard rule
from the brief, and ``tests/test_no_live_config.py`` enforces it.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"

# The file in each fixture directory that is the tool's main config.
MAIN = {
    "i3": "config",
    "picom": "picom.conf",
    "polybar": "config.ini",
    "dunst": "dunstrc",
}


def fixture_path(tool: str, name: str | None = None) -> Path:
    return FIXTURES / tool / (name or MAIN[tool])


def fixture_text(tool: str, name: str | None = None) -> str:
    return fixture_path(tool, name).read_text(encoding="utf-8")


def variants(text: str) -> dict[str, str]:
    """The same content under the awkward file conventions.

    CRLF and a missing final newline are the two things that quietly get
    normalised by careless parsers, so every fixture is also tested as both.
    """
    return {
        "lf": text,
        "crlf": text.replace("\n", "\r\n"),
        "no-final-newline": text.rstrip("\n"),
        "crlf-no-final-newline": text.replace("\n", "\r\n").rstrip("\r\n"),
    }


@pytest.fixture(scope="session", autouse=True)
def isolate_the_real_home(tmp_path_factory):
    """Point HOME and the XDG dirs at a sandbox for the whole session.

    Nothing in this suite may read or write the developer's own i3, picom,
    polybar or dunst config. If anything slips through, the watched paths are
    compared at the end of the session and the run fails.
    """
    import os

    real_home = Path.home()
    watched = [
        real_home / ".config/i3/config",
        real_home / ".config/picom/picom.conf",
        real_home / ".config/picom.conf",
        real_home / ".config/polybar/config.ini",
        real_home / ".config/dunst/dunstrc",
    ]

    def snapshot():
        return {
            str(p): (p.stat().st_mtime_ns, p.stat().st_size) if p.exists() else None
            for p in watched
        }

    before = snapshot()
    sandbox = tmp_path_factory.mktemp("sandbox-home")
    keys = ("HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CONFIG_DIRS")
    saved = {k: os.environ.get(k) for k in keys}
    os.environ["HOME"] = str(sandbox)
    for key in ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CONFIG_DIRS"):
        os.environ.pop(key, None)
    try:
        yield sandbox
    finally:
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        after = snapshot()
        assert before == after, f"a real config file was touched: {before} -> {after}"


@pytest.fixture
def fake_home(tmp_path: Path) -> Path:
    home = tmp_path / "home"
    home.mkdir()
    return home


def write_config(home: Path, tool: str, text: str | None = None) -> Path:
    """Put a fixture config at the path each tool would look for."""
    rel = {
        "i3": ".config/i3/config",
        "picom": ".config/picom/picom.conf",
        "polybar": ".config/polybar/config.ini",
        "dunst": ".config/dunst/dunstrc",
    }[tool]
    target = home / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text if text is not None else fixture_text(tool), encoding="utf-8")
    return target


def copy_tree(src: Path, dst: Path) -> Path:
    shutil.copytree(src, dst)
    return dst


def pytest_configure(config):
    """The UI tests render offscreen; there is no display here."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(scope="session")
def qapp():
    """One QApplication for every UI test; Qt refuses a second one."""
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    yield app
