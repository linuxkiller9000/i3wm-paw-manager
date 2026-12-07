"""``i3paw ui``: open the window on the config i3 actually reads."""

from __future__ import annotations

import sys

from ..config import paths
from ..config.backup import Guard
from ..tools.i3 import I3Session


def build(*, env: dict[str, str] | None = None, home: str | None = None):
    found = paths.discover_all(env=env, home=home)
    discovery = found.get("i3")
    if discovery is None or discovery.primary is None:
        raise SystemExit("i3paw: no i3 config found; run `i3paw doctor` to see where it looked")
    guard = Guard(env=env, home=home)
    return I3Session(discovery, guard)


def main(argv: list[str] | None = None) -> int:
    from PySide6.QtWidgets import QApplication

    from .shell import MainWindow

    app = QApplication(argv if argv is not None else sys.argv)
    app.setApplicationName("i3paw")
    session = build()
    window = MainWindow(session, session.guard)
    window.show()
    return app.exec()
