"""Which terminal this machine runs, and where that terminal keeps its config.

The wrong terminal is a valid config nothing reads, so this module is detection
first and paths second, and it says what it found rather than guessing. The
order is the one the plan set out, strongest evidence first:

1. the i3 binding that launches a terminal (``bindsym $mod+Return exec $term``,
   with i3's own ``set $term`` variables expanded), which is the most direct
   statement of intent on the machine and is already parsed by this package;
2. an existing config file, which is stronger evidence than being installed;
3. a running process, which catches the one that is open right now;
4. an installed binary;
5. ``$TERM`` and ``$TERM_PROGRAM`` of the process that started the app;
6. a choice remembered in ``$XDG_DATA_HOME/i3paw/terminal.json``, which wins
   over everything else because it is the one thing the person said out loud.

Two terminals are recognised and can never be a target: ``foot`` is Wayland-only
(its own description: a Wayland terminal emulator), so on i3 it cannot be what
draws the window; ``st`` is configured in ``config.h`` and needs a recompile, so
no file the app writes would change it. Both are reported with that sentence.
"""

from __future__ import annotations

import json
import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from .. import parsers
from .atomic import write_text_atomic
from .paths import Discovery, xdg_config_home, xdg_data_home

BINDING = 50
REMEMBERED = 100
CONFIG = 30
RUNNING = 20
INSTALLED = 10
ENVIRONMENT = 15


@dataclass(frozen=True)
class Terminal:
    """One emulator: how it is found, where it is configured, what can be done."""

    id: str
    label: str
    binaries: tuple[str, ...]
    configs: tuple[str, ...] = ()
    x11: bool = True
    writable: bool = False
    note: str = ""


TERMINALS: tuple[Terminal, ...] = (
    Terminal(
        "alacritty",
        "alacritty",
        ("alacritty",),
        (
            "alacritty/alacritty.toml",
            "alacritty.toml",
            ".config/alacritty/alacritty.toml",
            ".alacritty.toml",
        ),
        writable=True,
        note="TOML, reloaded on save when live_config_reload is on (its default)",
    ),
    Terminal(
        "kitty",
        "kitty",
        ("kitty",),
        (".config/kitty/kitty.conf",),
        note="recognised; kitty's own keys are not edited by this app yet",
    ),
    Terminal(
        "ghostty",
        "Ghostty",
        ("ghostty",),
        (".config/ghostty/config",),
        note="recognised; its config is not edited by this app yet",
    ),
    Terminal(
        "wezterm",
        "WezTerm",
        ("wezterm",),
        (".config/wezterm/wezterm.lua",),
        note="configured in Lua, so it is reported and not written",
    ),
    Terminal(
        "xterm",
        "xterm",
        ("xterm",),
        (".Xresources", ".Xdefaults"),
        writable=True,
        note="colours and face through Xresources",
    ),
    Terminal(
        "urxvt",
        "urxvt",
        ("urxvt", "rxvt-unicode"),
        (".Xresources", ".Xdefaults"),
        writable=True,
        note="colours and font through Xresources",
    ),
    Terminal(
        "xfce4-terminal",
        "xfce4-terminal",
        ("xfce4-terminal",),
        (".config/xfce4/terminal/terminalrc",),
        note="recognised; terminalrc is not edited by this app yet",
    ),
    Terminal(
        "konsole",
        "Konsole",
        ("konsole",),
        (".local/share/konsole",),
        note="recognised; its profile and colour scheme are not edited by this app yet",
    ),
    Terminal(
        "gnome-terminal",
        "GNOME Terminal",
        ("gnome-terminal",),
        (),
        note="its palette lives in dconf, which this app does not write",
    ),
    Terminal(
        "foot",
        "foot",
        ("foot",),
        (".config/foot/foot.ini",),
        x11=False,
        note="Wayland-only: it cannot draw a window on i3, so it is recorded and never written",
    ),
    Terminal(
        "st",
        "st",
        ("st",),
        (),
        note="configured in config.h and needs a recompile, so no file can theme it",
    ),
)

BY_ID: dict[str, Terminal] = {terminal.id: terminal for terminal in TERMINALS}
X11: tuple[Terminal, ...] = tuple(terminal for terminal in TERMINALS if terminal.x11)
WRITABLE: tuple[Terminal, ...] = tuple(terminal for terminal in TERMINALS if terminal.writable)


def _home(env: dict[str, str] | None, home: str | None) -> Path:
    if home:
        return Path(home)
    return Path((os.environ if env is None else env).get("HOME") or Path.home())


def _env(env: dict[str, str] | None) -> dict[str, str]:
    return dict(os.environ if env is None else env)


def alacritty_candidates(env: dict[str, str] | None = None, home: str | None = None) -> list[Path]:
    """alacritty(5), LOCATION: the XDG config dir first, then /etc."""
    cfg = xdg_config_home(env, home)
    h = _home(env, home)
    return [
        cfg / "alacritty" / "alacritty.toml",
        cfg / "alacritty.toml",
        h / ".config" / "alacritty" / "alacritty.toml",
        h / ".alacritty.toml",
        Path("/etc/alacritty/alacritty.toml"),
    ]


def xresources_candidates(env: dict[str, str] | None = None, home: str | None = None) -> list[Path]:
    """The file xrdb is usually pointed at, then the older name."""
    h = _home(env, home)
    return [h / ".Xresources", h / ".Xdefaults"]


def config_candidates(
    terminal_id: str, *, env: dict[str, str] | None = None, home: str | None = None
) -> list[Path]:
    if terminal_id == "alacritty":
        return alacritty_candidates(env, home)
    if terminal_id in ("xterm", "urxvt"):
        return xresources_candidates(env, home)
    terminal = BY_ID.get(terminal_id)
    if terminal is None:
        return []
    h = _home(env, home)
    return [h / relative for relative in terminal.configs]


def find_config(
    terminal_id: str, *, env: dict[str, str] | None = None, home: str | None = None
) -> Discovery:
    """The config file this terminal would read, and everything it pulls in."""
    cands = config_candidates(terminal_id, env=env, home=home)
    notes: list[str] = []
    primary: Path | None = None
    for candidate in cands:
        if candidate.is_file():
            primary = candidate
            break
    if primary is None:
        return Discovery(terminal_id, None, False, cands, [], ["no config file found"])
    return Discovery(terminal_id, primary, True, cands, [primary], notes)


@dataclass(frozen=True)
class Evidence:
    """One reason to believe a terminal is the one in use."""

    kind: str
    detail: str
    weight: int


@dataclass
class Candidate:
    terminal: Terminal
    evidence: list[Evidence] = field(default_factory=list)
    config: Path | None = None
    installed: bool = False
    running: bool = False

    @property
    def score(self) -> int:
        return sum(item.weight for item in self.evidence)

    @property
    def kinds(self) -> tuple[str, ...]:
        return tuple(item.kind for item in self.evidence)


@dataclass
class Detection:
    ranked: list[Candidate]
    chosen: Terminal | None
    remembered: bool = False
    ambiguous: bool = False
    notes: list[str] = field(default_factory=list)

    def candidate(self, terminal_id: str) -> Candidate | None:
        for candidate in self.ranked:
            if candidate.terminal.id == terminal_id:
                return candidate
        return None

    def evidence_for(self, terminal_id: str) -> list[Evidence]:
        found = self.candidate(terminal_id)
        return list(found.evidence) if found else []

    @property
    def summary(self) -> str:
        if self.chosen is None:
            return "no terminal found"
        if self.ambiguous:
            return f"{self.chosen.label} is the likeliest, but not by much"
        return f"{self.chosen.label}"


def i3_launches(text: str) -> list[tuple[str, str]]:
    """Terminals launched by the i3 config, with ``set $var`` values expanded."""
    document = parsers.i3.parse(text)
    variables: dict[str, str] = {}
    for entry in document.entries():
        if entry.key == "set" and entry.value:
            parts = entry.value.split(None, 1)
            if len(parts) == 2 and parts[0].startswith("$"):
                variables[parts[0]] = parts[1].strip().strip('"')

    found: list[tuple[str, str]] = []
    for entry in document.entries():
        if entry.key not in ("bindsym", "bindcode", "exec"):
            continue
        line = entry.value or ""
        expanded = line
        for name in sorted(variables, key=len, reverse=True):
            expanded = expanded.replace(name, variables[name])
        command = expanded.split("exec", 1)[1] if "exec" in expanded else expanded
        for token in command.replace("'", " ").replace('"', " ").split():
            name = os.path.basename(token)
            for terminal in TERMINALS:
                if name in terminal.binaries:
                    found.append((terminal.id, f"{entry.key} {line}".strip()))
    return found


def _running(binaries: tuple[str, ...], proc_root: Path | None) -> bool:
    root = Path(proc_root) if proc_root is not None else Path("/proc")
    if not root.is_dir():
        return False
    for entry in root.iterdir():
        if not entry.name.isdigit():
            continue
        try:
            name = (entry / "comm").read_text().strip()
        except OSError:
            continue
        if name in binaries:
            return True
    return False


def _from_environment(env: dict[str, str], binaries: tuple[str, ...]) -> str:
    for key in ("TERM_PROGRAM", "TERM"):
        value = (env.get(key) or "").lower()
        if not value:
            continue
        for binary in binaries:
            if value == binary or value.startswith(binary) or binary in value:
                return f"{key}={env.get(key)}"
    return ""


def memory_path(env: dict[str, str] | None = None, home: str | None = None) -> Path:
    return xdg_data_home(env, home) / "i3paw" / "terminal.json"


def recall(env: dict[str, str] | None = None, home: str | None = None) -> str | None:
    """The terminal the person chose in the app, if they chose one."""
    path = memory_path(env, home)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    chosen = data.get("terminal")
    return str(chosen) if chosen in BY_ID else None


def remember(
    terminal_id: str | None,
    *,
    env: dict[str, str] | None = None,
    home: str | None = None,
) -> Path:
    """Record the person's choice, keeping whatever else the file holds."""
    path = memory_path(env, home)
    data: dict[str, object] = {}
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            data = loaded
    except (OSError, ValueError):
        data = {}
    if terminal_id is None:
        data.pop("terminal", None)
    else:
        if terminal_id not in BY_ID:
            raise ValueError(f"{terminal_id!r} is not a terminal this app knows")
        data["terminal"] = terminal_id
    path.parent.mkdir(parents=True, exist_ok=True)
    write_text_atomic(path, json.dumps(data, indent=2, sort_keys=True) + "\n")
    return path


def detect(
    *,
    env: dict[str, str] | None = None,
    home: str | None = None,
    proc_root: Path | None = None,
    which=None,
    i3_text: str | None = None,
) -> Detection:
    """Rank the terminals this machine could be running, strongest evidence first."""
    environment = _env(env)
    locate = which or shutil.which
    notes: list[str] = []

    launches: list[tuple[str, str]] = []
    if i3_text is None:
        from . import paths as path_module

        try:
            discovery = path_module.discover("i3", env=env, home=home)
        except ValueError:  # pragma: no cover - i3 is always a known tool
            discovery = None
        if discovery is not None and discovery.primary is not None and discovery.exists:
            try:
                i3_text = discovery.primary.read_text(encoding="utf-8", errors="surrogateescape")
            except OSError as error:
                notes.append(f"could not read the i3 config: {error}")
    if i3_text:
        launches = i3_launches(i3_text)
        if not launches:
            notes.append("the i3 config names no terminal in a binding or an exec line")

    remembered = recall(env=env, home=home)
    candidates: list[Candidate] = []
    for terminal in TERMINALS:
        candidate = Candidate(terminal=terminal)
        discovery = find_config(terminal.id, env=env, home=home)
        candidate.config = discovery.primary if discovery.exists else None
        candidate.installed = any(locate(binary) for binary in terminal.binaries)
        candidate.running = _running(terminal.binaries, proc_root)

        for terminal_id, line in launches:
            if terminal_id == terminal.id:
                candidate.evidence.append(Evidence("i3 binding", line, BINDING))
        if candidate.config is not None:
            candidate.evidence.append(
                Evidence("config file", str(candidate.config), CONFIG)
            )
        if candidate.running:
            candidate.evidence.append(Evidence("running now", terminal.binaries[0], RUNNING))
        if candidate.installed:
            candidate.evidence.append(Evidence("installed", terminal.binaries[0], INSTALLED))
        found = _from_environment(environment, terminal.binaries)
        if found:
            candidate.evidence.append(Evidence("environment", found, ENVIRONMENT))
        if remembered == terminal.id:
            candidate.evidence.append(Evidence("chosen by hand", "remembered in the app", REMEMBERED))
        if candidate.evidence:
            candidates.append(candidate)

    candidates.sort(key=lambda item: (-item.score, TERMINALS.index(item.terminal)))

    chosen: Terminal | None = None
    if remembered:
        chosen = BY_ID[remembered]
        if not chosen.x11:
            notes.append(
                f"{chosen.label} was chosen by hand, but {chosen.note}"
            )
            chosen = None
    for candidate in candidates:
        if chosen is not None:
            break
        if candidate.terminal.x11 and candidate.score > 0:
            chosen = candidate.terminal
            break

    ranked = [candidate for candidate in candidates if candidate.terminal.x11]
    ambiguous = False
    if chosen is not None and not remembered:
        top = next((c for c in candidates if c.terminal.id == chosen.id), None)
        others = [c for c in candidates if c.terminal.id != chosen.id and c.terminal.x11]
        if top is not None and others:
            runner_up = others[0]
            weak = not {"i3 binding", "chosen by hand"} & set(top.kinds)
            if weak and top.score - runner_up.score < 10:
                ambiguous = True
                notes.append(
                    f"{top.terminal.label} and {runner_up.terminal.label} are equally "
                    "plausible; the app can be told which one to use"
                )
    if chosen is None:
        notes.append("no terminal was found; nothing will be written until one is chosen")
    elif not chosen.writable and chosen.note:
        notes.append(f"{chosen.label} is the terminal in use: {chosen.note}")
    for candidate in candidates:
        if not candidate.terminal.x11:
            notes.append(f"{candidate.terminal.label}: {candidate.terminal.note}")
    return Detection(ranked=ranked, chosen=chosen, remembered=bool(remembered), ambiguous=ambiguous, notes=notes)


__all__ = [
    "BINDING",
    "BY_ID",
    "CONFIG",
    "Candidate",
    "Detection",
    "ENVIRONMENT",
    "Evidence",
    "INSTALLED",
    "REMEMBERED",
    "RUNNING",
    "TERMINALS",
    "Terminal",
    "WRITABLE",
    "X11",
    "alacritty_candidates",
    "config_candidates",
    "detect",
    "find_config",
    "i3_launches",
    "memory_path",
    "recall",
    "remember",
    "xresources_candidates",
]
