"""The destructive prototype must stay out of the tree.

Deleting a file is easy to undo by accident. These tests make the removal a
property of the repo: the modules that could overwrite a backup cannot come
back without a test failing, and ``.bak`` stays owned by one module.
"""

from __future__ import annotations

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

GONE = [
    "config_parser.py",
    "backup_manager.py",
    "main.py",
    "tab_appearance.py",
    "tab_keybindings.py",
]

KEPT = ["ui_main.py", "style.qss"]


@pytest.mark.parametrize("name", GONE)
def test_prototype_modules_are_gone(name: str) -> None:
    assert not (ROOT / name).exists(), f"{name} is back; it must not be"


@pytest.mark.parametrize("name", KEPT)
def test_the_shell_and_stylesheet_are_kept(name: str) -> None:
    assert (ROOT / name).is_file()


def _python_files() -> list[Path]:
    files = list((ROOT / "src").rglob("*.py")) + list(ROOT.glob("*.py"))
    return [f for f in files if ".venv" not in f.parts]


def test_nothing_imports_the_deleted_modules() -> None:
    for path in _python_files():
        text = path.read_text(encoding="utf-8")
        for module in ("config_parser", "backup_manager"):
            assert f"import {module}" not in text, f"{path} imports {module}"
            assert f"from {module}" not in text, f"{path} imports {module}"


def test_only_the_guard_owns_the_bak_path() -> None:
    """One module decides what ``.bak`` means. Anywhere else is a bug."""
    owners: list[str] = []
    for path in _python_files():
        text = path.read_text(encoding="utf-8")
        if '".bak"' in text or "'.bak'" in text:
            owners.append(str(path.relative_to(ROOT)))
    assert owners == ["src/i3paw/config/backup.py"], owners
