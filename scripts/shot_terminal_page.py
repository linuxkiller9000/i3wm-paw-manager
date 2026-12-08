"""Render the terminal page offscreen and save it as a picture.

Used to look at the page while building it: the same fixture home the tests use,
the same window, grabbed with Qt's own renderer and written to a PNG. Nothing is
read from or written to a real config.

    QT_QPA_PLATFORM=offscreen PYTHONPATH=src python3 scripts/shot_terminal_page.py OUT.png
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from i3paw.config import terminals  # noqa: E402
from i3paw.config.backup import Guard  # noqa: E402
from i3paw.config.fonts import FontStatus  # noqa: E402
from i3paw.config.paths import Discovery  # noqa: E402
from i3paw.presets.terminal_adapter import TerminalAdapter  # noqa: E402
from i3paw.tools.i3 import I3Session  # noqa: E402
from i3paw.ui.shell import MainWindow  # noqa: E402

FIXTURES = ROOT / "tests" / "fixtures"


def build(tmp: Path):
    home = tmp / "home"
    folder = home / ".config" / "alacritty"
    folder.mkdir(parents=True)
    shutil.copy(FIXTURES / "alacritty" / "alacritty.toml", folder / "alacritty.toml")
    shutil.copy(FIXTURES / "alacritty" / "gruvbox.toml", folder / "gruvbox.toml")
    shutil.copy(FIXTURES / "xresources" / "Xresources", home / ".Xresources")

    i3 = tmp / "i3"
    i3.mkdir()
    shutil.copy(FIXTURES / "i3" / "config", i3 / "config")
    shutil.copy(FIXTURES / "i3" / "extra.conf", i3 / "extra.conf")
    session = I3Session(
        Discovery("i3", i3 / "config", True, [i3 / "config"], [i3 / "config", i3 / "extra.conf"]),
        Guard(data_root=tmp / "data", git=True),
    )

    env = {"HOME": str(home), "XDG_DATA_HOME": str(home / ".local/share")}
    detection = terminals.detect(
        env=env,
        home=str(home),
        i3_text=(FIXTURES / "i3" / "config").read_text(encoding="utf-8"),
        which=lambda binary: "/usr/bin/xterm" if binary == "xterm" else None,
    )
    adapter = TerminalAdapter(
        env=env,
        home=home,
        guard=Guard(data_root=tmp / "data2", git=True),
        detection=detection,
        fonts=lambda family: FontStatus(family, family == "DejaVu Sans Mono", reason="not here"),
    )
    adapter.xresources.query = lambda: ""
    return session, adapter


def main(argv: list[str]) -> int:
    app = QApplication.instance() or QApplication([])
    out = Path(argv[1]) if len(argv) > 1 else Path("/downloads/terminal-page.png")
    with tempfile.TemporaryDirectory() as folder:
        tmp = Path(folder)
        session, adapter = build(tmp)
        window = MainWindow(session, session.guard, terminal=adapter)
        titles = [window.sidebar.item(i).text() for i in range(window.sidebar.count())]
        row = titles.index("Terminal")
        window.resize(1180, 760)
        window.sidebar.setCurrentRow(row)
        app.processEvents()
        window.grab().save(str(out))
        tall = out.with_name(out.stem + "-full" + out.suffix)
        window.resize(1180, 1900)
        app.processEvents()
        window.grab().save(str(tall))

        # The page is taller than any window, so the lower half is grabbed by
        # scrolling to it: window, font, cursor and X resources.
        from PySide6.QtWidgets import QScrollArea

        page = window.terminal_page
        area = page.findChild(QScrollArea)
        bottom = out.with_name(out.stem + "-bottom" + out.suffix)
        window.resize(1180, 1000)
        app.processEvents()
        bar = area.verticalScrollBar()
        for label, fraction in (("middle", 0.55),):
            target = out.with_name(f"{out.stem}-{label}{out.suffix}")
            bar.setValue(int(bar.maximum() * fraction))
            app.processEvents()
            window.grab().save(str(target))

        # the font slot: scrolled to the row rather than to a fraction of the page
        font_row = next(r for r in page.rows if r.setting.name == "font.size")
        area.ensureWidgetVisible(font_row, 0, 40)
        app.processEvents()
        window.grab().save(str(out.with_name(out.stem + "-font" + out.suffix)))
        bar.setValue(bar.maximum())
        app.processEvents()
        window.grab().save(str(bottom))
        window.close()
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
