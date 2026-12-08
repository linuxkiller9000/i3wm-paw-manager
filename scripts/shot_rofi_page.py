"""Render the Launcher page offscreen and save a PNG, for looking at it."""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from PySide6.QtWidgets import QApplication  # noqa: E402

from i3paw.config.backup import Guard  # noqa: E402
from i3paw.config.paths import Discovery  # noqa: E402
from i3paw.tools.i3 import I3Session  # noqa: E402
from i3paw.tools.rofi import RofiSession, discover_rofi  # noqa: E402
from i3paw.ui.shell import MainWindow  # noqa: E402


def main() -> int:
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "/downloads/rofi-page.png")
    root = Path(tempfile.mkdtemp(prefix="i3paw-shot-"))
    home = root / "home"
    i3dir = home / ".config" / "i3"
    i3dir.mkdir(parents=True)
    shutil.copy(REPO / "tests" / "fixtures" / "i3" / "config", i3dir / "config")
    shutil.copy(REPO / "tests" / "fixtures" / "i3" / "extra.conf", i3dir / "extra.conf")
    rofi = home / ".config" / "rofi"
    rofi.mkdir(parents=True)
    shutil.copy(REPO / "tests" / "fixtures" / "rofi" / "config.rasi", rofi / "config.rasi")
    (rofi / "themes").mkdir()
    shutil.copy(
        REPO / "tests" / "fixtures" / "rofi" / "themes" / "gruvbox-dark-faded.rasi",
        rofi / "themes" / "gruvbox-dark-faded.rasi",
    )
    env = {"HOME": str(home)}
    os.environ["HOME"] = str(home)
    for key in ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CONFIG_DIRS"):
        os.environ.pop(key, None)

    guard = Guard(data_root=root / "data", git=True)
    i3 = I3Session(
        Discovery(
            tool="i3",
            primary=i3dir / "config",
            exists=True,
            files=[i3dir / "config", i3dir / "extra.conf"],
        ),
        guard,
    )
    rofi_session = RofiSession(
        discover_rofi(env=env, home=str(home)),
        guard,
        binary=None,
        families={"dejavu sans"},
        env=env,
        home=str(home),
    )

    app = QApplication.instance() or QApplication([])
    window = MainWindow(i3, guard, rofi=rofi_session)
    window.resize(1180, 900)
    titles = [window.sidebar.item(i).text() for i in range(window.sidebar.count())]
    index = titles.index("Launcher")
    window.sidebar.setCurrentRow(index)
    window.show()
    app.processEvents()
    app.processEvents()
    window.grab().save(str(out))
    print("sidebar:", titles)
    print("path label:", window.path_label.text())
    print("saved", out)

    # a second shot with one value staged, scrolled to the row that changed
    page = window.rofi_page
    row = page.rows[("window", "width")]
    row.control.setText("720px")
    row._emit()
    app.processEvents()
    page.scroll.ensureWidgetVisible(row, 0, 200)
    app.processEvents()
    window.grab().save(str(out.with_name(out.stem + "-staged.png")))
    print("staged:", page.status.text())
    print("saved", out.with_name(out.stem + "-staged.png"))

    # a third shot: the review dialog, which is what he sees before applying
    from i3paw.ui.shell import ReviewDialog

    edits = page.plan()
    verdicts = [rofi_session.validate_edit(edit) for edit in edits]
    dialog = ReviewDialog(edits, verdicts, window)
    dialog.resize(880, 520)
    dialog.show()
    app.processEvents()
    dialog.grab().save(str(out.with_name(out.stem + "-review.png")))
    print("saved", out.with_name(out.stem + "-review.png"))

    # a fourth shot: the list's own properties, which is where the booleans are
    dialog.close()
    page.scroll.ensureWidgetVisible(page.rows[("listview", "lines")], 0, 320)
    app.processEvents()
    window.grab().save(str(out.with_name(out.stem + "-list.png")))
    print("saved", out.with_name(out.stem + "-list.png"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
