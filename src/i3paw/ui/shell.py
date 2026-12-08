"""The window: a sidebar of pages, and one apply pipeline behind all of them.

Nothing is written until Review and apply. Review builds the candidate text for
every staged change, hands each file to ``i3 -C`` on a temporary probe, and only
then offers to apply. Apply writes the files atomically, keeps the backup
history, and rolls every file back if one of them fails.
"""

from __future__ import annotations

import shutil
from pathlib import Path

from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ..schema.i3 import GROUPS
from .bar_page import BarPage
from .colours_page import ColoursPage
from .extras import owner_for, plan_extras
from .presets_page import add_page as add_presets_page
from .keys_page import KeysPage
from .modes_page import ModesPage
from .settings_page import GroupPage
from .variables_page import VariablesPage

def _stylesheet() -> Path | None:
    """style.qss ships at the repo root; look there as well as beside the module."""
    here = Path(__file__).resolve()
    for candidate in (
        here.with_name("style.qss"),
        here.parents[3] / "style.qss",
        here.parents[2] / "style.qss",
    ):
        if candidate.is_file():
            return candidate
    return None


def _arrow_icons() -> dict[str, str]:
    """Draw the little up/down triangles QSS cannot draw on its own.

    Qt's stylesheet language has no triangle primitive, and the border trick
    renders as a dash. Two 9x6 PNGs drawn with QPainter cost nothing and keep
    the controls legible on the dark background.
    """
    import tempfile

    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtGui import QColor, QPainter, QPixmap, QPolygon

    folder = Path(tempfile.mkdtemp(prefix="i3paw-icons-"))
    paths: dict[str, str] = {}
    for name, pointing_up in (("up", True), ("down", False)):
        pixmap = QPixmap(9, 6)
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor("#a6adc8"))
        points = (
            [QPoint(0, 5), QPoint(8, 5), QPoint(4, 0)]
            if pointing_up
            else [QPoint(0, 0), QPoint(8, 0), QPoint(4, 5)]
        )
        painter.drawPolygon(QPolygon(points))
        painter.end()
        target = folder / f"{name}.png"
        pixmap.save(str(target))
        paths[name] = str(target)
    return paths


STYLE = _stylesheet()


class ReviewDialog(QDialog):
    """The diff and the validator's verdict, before anything is written."""

    def __init__(self, edits, verdicts, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Review changes")
        self.resize(880, 620)
        layout = QVBoxLayout(self)

        summary = QLabel(
            f"{len(edits)} file{'s' if len(edits) != 1 else ''} would change. "
            "Each file is checked with its own tool before anything is written."
        )
        summary.setWordWrap(True)
        layout.addWidget(summary)

        body = QPlainTextEdit()
        body.setReadOnly(True)
        body.setLineWrapMode(QPlainTextEdit.NoWrap)
        parts: list[str] = []
        for edit, verdict in zip(edits, verdicts):
            parts.append(f"=== {edit.path}   ({edit.summary})")
            parts.append(edit.diff)
            state = "ok" if verdict.ok else "REJECTED"
            parts.append(f"--- {verdict.checked_by}: {state}   {verdict.message}".rstrip())
            parts.append("")
        body.setPlainText("\n".join(parts))
        layout.addWidget(body, 1)

        self.buttons = QDialogButtonBox()
        self.apply_button = QPushButton("Apply")
        self.apply_button.setEnabled(all(v.ok for v in verdicts))
        self.buttons.addButton(self.apply_button, QDialogButtonBox.AcceptRole)
        self.buttons.addButton("Cancel", QDialogButtonBox.RejectRole)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)


class MainWindow(QMainWindow):
    def __init__(self, session, guard=None, picom=None, polybar=None, dunst=None,
                 terminal=None, rofi=None, absent=None) -> None:
        super().__init__()
        self.session = session
        self.guard = guard
        self.picom = picom
        self.polybar = polybar
        self.dunst = dunst
        self.terminal = terminal
        self.rofi = rofi
        # Tools whose config discovery did not find. Their pages are still in the
        # sidebar, opening on an explanation and a way to a file: a page that
        # disappears reads as "the app does not do that".
        self.absent: dict[str, object] = dict(absent or {})
        self.setWindowTitle("i3paw")
        self.resize(1180, 760)
        if STYLE is not None:
            sheet = STYLE.read_text(encoding="utf-8")
            for name, path in _arrow_icons().items():
                sheet = sheet.replace(f"@{name.upper()}@", path)
            self.setStyleSheet(sheet)

        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        root.addWidget(self._header())

        middle = QHBoxLayout()
        middle.setContentsMargins(0, 0, 0, 0)
        middle.setSpacing(0)

        self.sidebar = QListWidget()
        self.sidebar.setObjectName("sidebar")
        self.sidebar.setFixedWidth(210)
        self.sidebar.setFrameShape(QListWidget.NoFrame)
        middle.addWidget(self.sidebar)

        self.stack = QStackedWidget()
        middle.addWidget(self.stack, 1)
        root.addLayout(middle, 1)

        root.addWidget(self._footer())

        self.pages: list[object] = []
        self.picom_pages: list[object] = []
        self.polybar_pages: list[object] = []
        self.dunst_pages: list[object] = []
        self.terminal_pages: list[object] = []
        self.rofi_pages: list[object] = []
        self._build_pages()

        self.sidebar.currentRowChanged.connect(self.stack.setCurrentIndex)
        self.sidebar.currentRowChanged.connect(self._update_path)
        self.sidebar.setCurrentRow(0)
        self._update_staged()

    # -- chrome -----------------------------------------------------------
    def _header(self) -> QWidget:
        bar = QWidget()
        bar.setObjectName("header")
        row = QHBoxLayout(bar)
        row.setContentsMargins(18, 12, 18, 12)
        row.setSpacing(12)

        title = QLabel("i3paw")
        title.setObjectName("appTitle")
        row.addWidget(title)

        self.path_label = QLabel("")
        self.path_label.setObjectName("pathLabel")
        row.addWidget(self.path_label, 1)

        self.state_label = QLabel("")
        self.state_label.setObjectName("stateLabel")
        row.addWidget(self.state_label)
        return bar

    def _footer(self) -> QWidget:
        bar = QWidget()
        bar.setObjectName("footer")
        row = QHBoxLayout(bar)
        row.setContentsMargins(18, 10, 18, 10)
        row.setSpacing(10)

        self.staged_label = QLabel("No changes")
        self.staged_label.setObjectName("stagedLabel")
        row.addWidget(self.staged_label, 1)

        self.revert_button = QPushButton("Discard")
        self.revert_button.setEnabled(False)
        self.revert_button.clicked.connect(self.reload)
        row.addWidget(self.revert_button)

        self.review_button = QPushButton("Review and apply")
        self.review_button.setObjectName("primaryButton")
        self.review_button.setEnabled(False)
        self.review_button.clicked.connect(self.review)
        row.addWidget(self.review_button)
        return bar

    def _build_pages(self) -> None:
        late = {"Variables", "Blocks"}
        for group in GROUPS:
            if group.name in late:
                # Variables has its own page; Blocks is a list of what other
                # pages own, so it sits at the end rather than in the middle.
                continue
            self._add_page(group.name, GroupPage(self.session, group))
        self.keys_page = KeysPage(self.session)
        self._add_page("Keys", self.keys_page)
        self.modes_page = ModesPage(self.session)
        self._add_page("Modes", self.modes_page)
        self.bar_page = BarPage(self.session)
        self._add_page("Bar", self.bar_page)
        if self.polybar is not None:
            from .polybar_bar_page import PolybarBarPage

            from .polybar_module_page import PolybarModulePage

            self.polybar_bar_page = PolybarBarPage(self.polybar)
            self._add_page("Polybar", self.polybar_bar_page)
            self.polybar_module_page = PolybarModulePage(self.polybar)
            self._add_page("Polybar modules", self.polybar_module_page)
            from .polybar_includes_page import PolybarIncludesPage

            self.polybar_includes_page = PolybarIncludesPage(self.polybar)
            self._add_page("Polybar includes", self.polybar_includes_page)
            self.polybar_pages = [
                self.polybar_bar_page,
                self.polybar_module_page,
                self.polybar_includes_page,
            ]
        elif "polybar" in self.absent:
            self._add_page(
                "Polybar",
                self._missing_page(
                    "polybar",
                    "Polybar",
                    "This page would edit the bar's keys, its modules and the files it includes.",
                    covers="Polybar modules and Polybar includes",
                ),
            )
        if self.dunst is not None:
            from .dunst_page import DunstPage
            from .dunst_rules_page import DunstRulesPage

            self.dunst_page = DunstPage(self.dunst)
            self._add_page("Notifications", self.dunst_page)
            self.dunst_rules_page = DunstRulesPage(self.dunst)
            self._add_page("Notification rules", self.dunst_rules_page)
            self.dunst_pages = [self.dunst_page, self.dunst_rules_page]
        elif "dunst" in self.absent:
            self._add_page(
                "Notifications",
                self._missing_page(
                    "dunst",
                    "Notifications",
                    "This page would edit dunst's global settings and its notification rules.",
                    covers="Notification rules",
                ),
            )
        if self.terminal is not None:
            from .terminal_page import TerminalPage

            self.terminal_page = TerminalPage(self.terminal)
            self._add_page("Terminal", self.terminal_page)
            self.terminal_pages = [self.terminal_page]

        if self.rofi is not None:
            from .rofi_page import RofiPage

            self.rofi_page = RofiPage(self.rofi)
            self._add_page("Launcher", self.rofi_page)
            self.rofi_pages = [self.rofi_page]
        elif "rofi" in self.absent:
            self._add_page(
                "Launcher",
                self._missing_page(
                    "rofi",
                    "Launcher",
                    "This page would edit the launcher's colours, dimensions and font.",
                ),
            )
        if self.picom is not None:
            from .animations_page import AnimationsPage
            from .picom_page import PicomPage
            from .rules_page import RulesPage
            from .wintypes_page import WintypesPage

            self.picom_page = PicomPage(self.picom)
            self._add_page("picom", self.picom_page)
            self.wintypes_page = WintypesPage(self.picom)
            self._add_page("Window types", self.wintypes_page)
            self.rules_page = RulesPage(self.picom)
            self._add_page("Rules", self.rules_page)
            self.animations_page = AnimationsPage(self.picom)
            self._add_page("Animations", self.animations_page)
            self.picom_pages = [
                self.picom_page,
                self.wintypes_page,
                self.rules_page,
                self.animations_page,
            ]
        elif "picom" in self.absent:
            self._add_page(
                "picom",
                self._missing_page(
                    "picom",
                    "picom",
                    "This page would edit picom's options, window-type rules, the rules "
                    "list and the animation presets.",
                    covers="Window types, Rules and Animations",
                ),
            )
        self.colours_page = ColoursPage(self.session)
        self._add_page("Colours", self.colours_page)
        self.variables_page = VariablesPage(self.session)
        self._add_page("Variables", self.variables_page)
        for group in GROUPS:
            if group.name == "Blocks":
                self._add_page(group.name, GroupPage(self.session, group))
        from .extras import add_pages

        add_pages(self)
        add_presets_page(self)
        self._update_path(self.sidebar.currentRow())

    # -- the path in the header -------------------------------------------
    def _paths_for_page(self, page) -> list:
        """The files the page's own tool reads, not the i3 config's."""
        if page is None:
            return []
        own = getattr(page, "paths", None)
        if callable(own):
            return list(own())
        for pages, session in (
            (self.polybar_pages, self.polybar),
            (self.dunst_pages, self.dunst),
            (self.terminal_pages, self.terminal),
            (self.picom_pages, self.picom),
            (self.rofi_pages, self.rofi),
        ):
            if page in pages and session is not None:
                files = getattr(session, "files", None)
                paths = list(files()) if callable(files) else list(session.paths)
                return paths
        primary = self.session.primary
        return [primary] if primary else []

    def _update_path(self, row: int | None = None) -> None:
        """Show the config the current page edits, and how many files it reads."""
        if row is None:
            row = self.sidebar.currentRow()
        page = self.pages[row] if 0 <= row < len(self.pages) else None
        paths = self._paths_for_page(page)
        if not paths:
            self.path_label.setText("no config found for this page")
            self.path_label.setToolTip("")
            return
        extra = len(paths) - 1
        text = str(paths[0])
        if extra:
            text += f"  (+{extra} more file{'s' if extra != 1 else ''})"
        self.path_label.setText(text)
        self.path_label.setToolTip("\n".join(str(path) for path in paths))

    def _missing_page(self, tool: str, label: str, purpose: str, covers: str = ""):
        """The page a tool gets when discovery found no config for it."""
        from .missing import MissingPage, state_sentence

        discovery = self.absent[tool]
        page = MissingPage(
            tool=tool,
            title=label,
            state=state_sentence(tool, shutil.which(tool) is not None),
            purpose=purpose,
            covers=covers,
            looked_in=[str(path) for path in getattr(discovery, "candidates", [])],
        )
        page.picked.connect(lambda path, tool=tool: self._pick_path(tool, path))
        return page

    def _pick_path(self, tool: str, path: str) -> None:
        """Take the path the user picked, remember it, and build the real page."""
        from ..config import paths as config_paths

        from .app import build_dunst, build_picom, build_polybar, build_rofi

        builders = {
            "picom": build_picom,
            "polybar": build_polybar,
            "dunst": build_dunst,
            "rofi": build_rofi,
        }
        try:
            config_paths.save_override(tool, path)
            session = builders[tool]()
        except Exception as error:  # noqa: BLE001 - shown to the user
            QMessageBox.warning(self, "That file could not be read", str(error))
            return
        if session is None:
            QMessageBox.warning(
                self,
                "That file could not be read",
                f"i3paw could not read {path} as a {tool} config, so nothing was changed.",
            )
            return
        setattr(self, tool, session)
        self.absent.pop(tool, None)
        self.reload()
        self.staged_label.setText(f"using {path}")

    def _add_page(self, title: str, page) -> None:
        self.stack.addWidget(page)
        self.pages.append(page)
        item = QListWidgetItem(title)
        self.sidebar.addItem(item)
        if hasattr(page, "edited"):
            page.edited.connect(self._update_staged)

    # -- staging ----------------------------------------------------------
    @staticmethod
    def _page_changes(page) -> list:
        if hasattr(page, "changes"):
            changes = page.changes()
            if isinstance(changes, dict):
                return list(changes.items())
        if hasattr(page, "summary") and hasattr(page, "is_staged"):
            return [page.summary()] if page.is_staged() else []
        if hasattr(page, "colours"):
            return list(page.colours())
        if hasattr(page, "variables"):
            return list(page.variables()) + list(getattr(page, "renames", []))
        return []

    def staged(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for index, page in enumerate(self.pages):
            number = len(self._page_changes(page))
            if number:
                counts[self.sidebar.item(index).text()] = number
        return counts

    def _update_staged(self) -> None:
        counts = self.staged()
        total = sum(counts.values())
        self.review_button.setEnabled(bool(total))
        self.revert_button.setEnabled(bool(total))
        if not total:
            self.staged_label.setText("No changes")
            self.state_label.setText("")
            return
        where = ", ".join(f"{name} ({count})" for name, count in counts.items())
        self.staged_label.setText(f"{total} staged change{'s' if total != 1 else ''}: {where}")
        self.state_label.setText("unsaved")

    # -- apply ------------------------------------------------------------
    def plan(self):
        """One plan for the whole window.

        Settings, colours and variables are planned together because they are
        all line edits on the same documents. Binding operations are planned
        from their own row objects, so they are planned separately and the two
        results may not touch the same file: two edits built from the same
        baseline would fight over it at write time.
        """
        changes: dict[str, str] = {}
        colours: list[tuple[object, str]] = []
        variables: list[tuple[str, str]] = []
        renames: list[tuple[str, str]] = []
        for page in self.pages:
            # picom, polybar and dunst each plan their own files, and their
            # section-and-key changes are not i3 directives.
            if page in self.picom_pages or page in self.polybar_pages:
                continue
            if page in self.dunst_pages:
                continue
            if page in self.terminal_pages or page in self.rofi_pages:
                continue
            if hasattr(page, "changes"):
                changes.update(page.changes())
            if hasattr(page, "colours"):
                colours.extend(page.colours())
            if hasattr(page, "variables"):
                variables.extend(page.variables())
                renames.extend(getattr(page, "renames", []))
        line_edits = self.session.plan_mixed(
            changes=changes, colours=colours, variables=variables, renames=renames
        )
        binding_edits: list = []
        for page in (self.keys_page, self.modes_page):
            binding_edits.extend(page.plan())
        paths = {edit.path for edit in line_edits} & {edit.path for edit in binding_edits}
        if paths:
            names = ", ".join(sorted(path.name for path in paths))
            raise ValueError(
                f"changes from more than one page touch {names}. "
                "Apply the binding changes first, then the rest."
            )
        polybar_edits = self._plan_polybar()
        if polybar_edits and (line_edits or binding_edits):
            raise ValueError(
                "the polybar changes are restarted and checked on their own. "
                "Apply them first, then the rest."
            )
        dunst_edits = self._plan_dunst()
        picom_edits = self._plan_picom()
        if dunst_edits and (line_edits or binding_edits or picom_edits or polybar_edits):
            raise ValueError(
                "the notification changes are reloaded and checked on their own. "
                "Apply them first, then the rest."
            )
        terminal_edits = self._plan_terminal()
        rofi_edits = self._plan_rofi()
        others = (
            line_edits + binding_edits + polybar_edits + dunst_edits + terminal_edits + rofi_edits
        )
        if picom_edits and others:
            # picom's check starts the compositor against the candidate, and its
            # file is not an i3 config: in a mixed set the whole thing goes to a
            # session that cannot check or undo the picom file
            names = ", ".join(sorted({edit.path.name for edit in picom_edits}))
            raise ValueError(
                f"the picom changes are checked on their own: {names} would go with "
                "another tool's edits. Apply the picom changes first, then the rest."
            )
        return (
            line_edits
            + binding_edits
            + picom_edits
            + polybar_edits
            + dunst_edits
            + terminal_edits
            + rofi_edits
            + plan_extras(
                self, line_edits + binding_edits + picom_edits + polybar_edits + dunst_edits
            )
        )

    def _plan_terminal(self) -> list:
        """What the terminal page has staged: one edit per file it writes."""
        if self.terminal is None or not self.terminal_pages:
            return []
        staged = [page for page in self.terminal_pages if page.is_staged()]
        if not staged:
            return []
        return staged[0].plan()

    def _reload_terminal(self) -> None:
        if self.terminal is None:
            return
        for session in (self.terminal.alacritty, self.terminal.xresources):
            if session is not None:
                session.load()

    def _plan_polybar(self) -> list:
        """What the two polybar pages have staged, as one edit of one file.

        Both pages edit the same file from the same baseline, so staging on
        both at once is refused rather than merged: the second edit would be
        built on text the first one is about to replace.
        """
        if self.polybar is None or not self.polybar_pages:
            return []
        staged = [page for page in self.polybar_pages if page.is_staged()]
        if len(staged) > 1:
            names = " and ".join(
                self.sidebar.item(self.pages.index(page)).text() for page in staged
            )
            raise ValueError(
                f"changes from more than one page touch {self.polybar.primary.name}: {names}. "
                "Apply one of them first."
            )
        return staged[0].plan() if staged else []

    def _plan_dunst(self) -> list:
        """What the notifications page has staged: one edit per file it touches."""
        if self.dunst is None or not self.dunst_pages:
            return []
        staged = [page for page in self.dunst_pages if page.is_staged()]
        if len(staged) > 1:
            names = ", ".join(
                self.sidebar.item(self.stack.indexOf(page)).text() for page in staged
            )
            raise ValueError(
                f"both {names} have staged changes, and both write dunstrc and its "
                "drop-ins. Apply one of them before staging the other."
            )
        return staged[0].plan() if staged else []

    def _plan_rofi(self) -> list:
        """What the launcher page has staged: its own files, and no reload."""
        if self.rofi is None or not self.rofi_pages:
            return []
        staged = [page for page in self.rofi_pages if page.is_staged()]
        return staged[0].plan() if staged else []

    def _plan_picom(self) -> list:
        """Everything staged in the four picom pages, as one edit of one file."""
        if self.picom is None or not self.picom_pages:
            return []
        staged: dict = {}
        if self.picom_page.changes():
            staged["options"] = self.picom_page.changes()
        if self.picom_page.lists():
            staged["lists"] = self.picom_page.lists()
        if self.wintypes_page.cells_changed():
            staged["wintypes"] = self.wintypes_page.cells_changed()
        if self.rules_page.is_staged():
            staged["rules"] = self.rules_page.changes()
        if self.animations_page.is_staged():
            staged["animations"] = self.animations_page.changes()
        if not staged:
            return []
        return self.picom.plan_mixed(**staged)

    def review(self) -> None:
        try:
            edits = self.plan()
        except (KeyError, ValueError) as error:
            QMessageBox.warning(self, "Cannot build the change", str(error))
            return
        if not edits:
            self._update_staged()
            return
        owner = self._owner(edits)
        verdicts = [owner.validate_edit(edit) for edit in edits]
        dialog = ReviewDialog(edits, verdicts, self)
        if dialog.exec() != QDialog.Accepted:
            return
        try:
            result = owner.apply(edits)
        except Exception as error:  # noqa: BLE001 - shown to the user, not swallowed
            QMessageBox.critical(self, "Apply failed", str(error))
            self.reload()
            return
        message = "Applied."
        if owner is self.polybar:
            message += " polybar was restarted; had it come back without a bar, the file would have been put back."
        elif self.dunst is not None and owner is self.dunst:
            message += (
                " dunst was asked to reload; had it not come back, the file would have been "
                "put back."
            )
        elif getattr(result, "reloaded", False):
            message += " i3 reloaded."
        if self.picom is not None and any(str(e.path) == str(self.picom.primary) for e in edits):
            message += " picom is not restarted for you; send it SIGUSR1 to pick the file up."
        self.state_label.setText("applied")
        self.staged_label.setText(message)
        self.reload(quiet=True)

    def _owner(self, edits):
        """Which session applies these edits: the one whose file they are.

        polybar's apply restarts the bar and puts the file back when no bar
        comes up, so its edits cannot go through the i3 session.
        """
        if self.picom is not None and edits:
            files = {str(path) for path in self.picom.paths}
            if {str(edit.path) for edit in edits} <= files:
                return self.picom
        if self.polybar is not None and edits:
            files = {str(path) for path in self.polybar.paths}
            if {str(edit.path) for edit in edits} <= files:
                return self.polybar
        if self.dunst is not None and edits:
            files = {str(path) for path in self.dunst.files()}
            if {str(edit.path) for edit in edits} <= files:
                return self.dunst
        if self.terminal is not None and edits:
            files = {str(path) for path in self.terminal.paths}
            if {str(edit.path) for edit in edits} <= files:
                return self.terminal
        if self.rofi is not None and edits:
            files = {str(path) for path in self.rofi.files()}
            if {str(edit.path) for edit in edits} <= files:
                return self.rofi
        extra = owner_for(self, edits)
        if extra is not None:
            return extra
        return self.session

    def reload(self, quiet: bool = False) -> None:
        self.session.load()
        if self.picom is not None:
            self.picom.load()
        if self.polybar is not None:
            self.polybar.load()
        if self.dunst is not None:
            self.dunst.load()
        self._reload_terminal()
        if self.rofi is not None:
            self.rofi.load()
        while self.stack.count():
            widget = self.stack.widget(0)
            self.stack.removeWidget(widget)
            widget.deleteLater()
        self.pages = []
        self.picom_pages = []
        self.polybar_pages = []
        self.dunst_pages = []
        self.terminal_pages = []
        self.rofi_pages = []
        self.sidebar.clear()
        self._build_pages()
        self.sidebar.setCurrentRow(0)
        if not quiet:
            self.staged_label.setText("No changes")
        self._update_staged()
