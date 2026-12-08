"""Finding the config files, exactly the way each tool finds them.

Every search order here was read out of the tool's own source or manual, not
recalled:

* i3 (src/config.c): ``$XDG_CONFIG_HOME/i3/config``, ``~/.i3/config``, then
  ``$XDG_CONFIG_DIRS/i3/config``, then ``/etc/i3/config``.
* picom (picom(1), CONFIGURATION FILES): ``$XDG_CONFIG_HOME/picom.conf``, then
  ``$XDG_CONFIG_HOME/picom/picom.conf``, then the same two under each
  ``$XDG_CONFIG_DIRS``.
* polybar (polybar(1)): ``$XDG_CONFIG_HOME/polybar/config``, ``.../config.ini``,
  then the XDG dirs, then ``/etc/polybar/config.ini``.
* dunst (src/settings.c): the first XDG base dir containing ``dunst/dunstrc``,
  then that file's ``dunstrc.d/*`` drop-ins in alphabetical order.

Each tool can also pull in other files: i3 ``include`` (shell-expanded, so
globs work), picom ``@include``, polybar ``include-file``/``include-directory``,
dunst drop-ins. Discovery follows those so the app never edits half a config.
"""

from __future__ import annotations

import glob
import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from .. import parsers

TOOLS = ("i3", "picom", "polybar", "dunst")
# Tools that can also be pointed at a path by hand. rofi is here but not in
# TOOLS: its search order lives in tools/rofi.py, and a picked path has to be
# remembered and read back like any other.
OVERRIDE_TOOLS = (*TOOLS, "rofi")


def _env(env: dict[str, str] | None) -> dict[str, str]:
    return dict(os.environ if env is None else env)


def _home(env: dict[str, str] | None, home: str | None) -> Path:
    if home:
        return Path(home)
    return Path(_env(env).get("HOME") or Path.home())


def xdg_config_home(env: dict[str, str] | None = None, home: str | None = None) -> Path:
    e = _env(env)
    value = e.get("XDG_CONFIG_HOME", "")
    if value:
        return Path(value)
    return _home(env, home) / ".config"


def xdg_config_dirs(env: dict[str, str] | None = None) -> list[Path]:
    e = _env(env)
    raw = e.get("XDG_CONFIG_DIRS", "")
    if not raw:
        return [Path("/etc/xdg")]
    return [Path(p) for p in raw.split(":") if p]


def xdg_data_home(env: dict[str, str] | None = None, home: str | None = None) -> Path:
    e = _env(env)
    value = e.get("XDG_DATA_HOME", "")
    if value:
        return Path(value)
    return _home(env, home) / ".local" / "share"


def candidates(tool: str, env: dict[str, str] | None = None, home: str | None = None) -> list[Path]:
    h = _home(env, home)
    cfg = xdg_config_home(env, home)
    dirs = xdg_config_dirs(env)
    out: list[Path] = []

    if tool == "i3":
        out.append(cfg / "i3" / "config")
        out.append(h / ".i3" / "config")
        out.extend(d / "i3" / "config" for d in dirs)
        out.append(Path("/etc/i3/config"))
    elif tool == "picom":
        out.append(cfg / "picom.conf")
        out.append(cfg / "picom" / "picom.conf")
        for d in dirs:
            out.append(d / "picom.conf")
            out.append(d / "picom" / "picom.conf")
    elif tool == "polybar":
        out.append(cfg / "polybar" / "config")
        out.append(cfg / "polybar" / "config.ini")
        out.append(h / ".config" / "polybar" / "config")
        out.append(h / ".config" / "polybar" / "config.ini")
        out.extend(d / "polybar" / "config.ini" for d in dirs)
        out.append(Path("/etc/polybar/config.ini"))
    elif tool == "dunst":
        out.append(cfg / "dunst" / "dunstrc")
        out.extend(d / "dunst" / "dunstrc" for d in dirs)
    else:
        raise ValueError(f"unknown tool {tool!r}")
    return out


def settings_path(env: dict[str, str] | None = None, home: str | None = None) -> Path:
    return xdg_data_home(env, home) / "i3paw" / "settings.json"


def save_override(
    tool: str, path: str | Path, *, env: dict[str, str] | None = None, home: str | None = None
) -> Path:
    """Remember a config path the user picked in the app.

    Discovery reads these back, so a config in a non-standard place is
    recoverable from inside the app instead of by editing files by hand.
    """
    if tool not in OVERRIDE_TOOLS:
        raise ValueError(f"unknown tool {tool!r}")
    from .atomic import write_text_atomic

    target = settings_path(env, home)
    data: dict = {}
    if target.is_file():
        try:
            loaded = json.loads(target.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            loaded = {}
        if isinstance(loaded, dict):
            data = loaded
    known = data.get("paths")
    if not isinstance(known, dict):
        known = {}
    known[tool] = str(Path(path).expanduser())
    data["paths"] = known
    target.parent.mkdir(parents=True, exist_ok=True)
    write_text_atomic(target, json.dumps(data, indent=2, sort_keys=True) + "\n")
    return target


def load_overrides(env: dict[str, str] | None = None, home: str | None = None) -> dict[str, str]:
    """Explicit paths the user picked in the app, if any."""
    path = settings_path(env, home)
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    paths = data.get("paths") if isinstance(data, dict) else None
    if not isinstance(paths, dict):
        return {}
    return {k: str(v) for k, v in paths.items() if k in OVERRIDE_TOOLS and v}


@dataclass
class Discovery:
    tool: str
    primary: Path | None
    exists: bool
    candidates: list[Path] = field(default_factory=list)
    files: list[Path] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def missing(self) -> bool:
        return not self.exists


def _expand_vars(text: str, env: dict[str, str]) -> str:
    """Expand ``$VAR`` and ``${VAR}`` from the given environment, not the process one."""

    def repl(match: re.Match[str]) -> str:
        name = match.group(1) or match.group(2)
        return env.get(name, match.group(0))

    return re.sub(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}|\$([A-Za-z_][A-Za-z0-9_]*)", repl, text)


def _expand_i3_include(
    pattern: str, base_dir: Path, home: Path, env: dict[str, str]
) -> list[Path]:
    """Expand an i3 ``include`` argument the way wordexp does.

    i3 runs the argument through ``wordexp`` and then ``realpath``, so a
    relative path is resolved against i3's working directory, which the app
    cannot see. We try the config file's directory first and ``$HOME`` second
    and record the ambiguity instead of guessing silently.
    """
    expanded = _expand_vars(pattern, env)
    if expanded.startswith("~"):
        expanded = str(home) + expanded[1:]
    if os.path.isabs(expanded):
        return sorted(Path(p) for p in glob.glob(expanded)) or (
            [Path(expanded)] if os.path.exists(expanded) else []
        )
    found: list[Path] = []
    for base in (base_dir, home):
        hits = sorted(Path(p) for p in glob.glob(str(base / expanded)))
        for hit in hits:
            if hit not in found:
                found.append(hit)
    return found


def _include_chain(
    tool: str, primary: Path, home: Path, notes: list[str], env: dict[str, str]
) -> list[Path]:
    """Every file the tool will read for this config, primary first."""
    files: list[Path] = [primary]
    try:
        text = primary.read_text(encoding="utf-8", errors="surrogateescape")
    except OSError as exc:
        notes.append(f"could not read {primary}: {exc}")
        return files

    if tool == "i3":
        doc = parsers.i3.parse(text)
        for pattern in doc.includes():
            hits = _expand_i3_include(pattern, primary.parent, home, env)
            if not hits:
                notes.append(f"include {pattern!r} matched nothing")
            for hit in hits:
                if hit not in files:
                    files.append(hit)
        relative = [
            p
            for p in doc.includes()
            if not _expand_vars(p, env).startswith("~")
            and not os.path.isabs(_expand_vars(p, env))
        ]
        if relative:
            notes.append(
                "a relative include was resolved against the config directory "
                "and $HOME; i3 itself resolves it against its own working directory"
            )
    elif tool == "picom":
        doc = parsers.picom.parse(text)
        cfg = primary.parent
        for pattern in doc.includes():
            for base in (cfg, cfg / "picom" / "include"):
                candidate = base / pattern
                if candidate.is_file():
                    if candidate not in files:
                        files.append(candidate)
                    break
            else:
                notes.append(f"@include {pattern!r} not found")
    elif tool == "polybar":
        doc = parsers.polybar.parse(text)
        for entry in doc.entries():
            if entry.key not in ("include-file", "include-directory") or not entry.value:
                continue
            raw = entry.value.strip().strip('"')
            target = Path(os.path.expanduser(raw))
            if not target.is_absolute():
                target = primary.parent / target
            if entry.key == "include-file":
                if target.is_file() and target not in files:
                    files.append(target)
                elif not target.is_file():
                    notes.append(f"include-file {raw!r} not found")
            else:
                if target.is_dir():
                    for child in sorted(target.iterdir()):
                        if child.is_file() and child not in files:
                            files.append(child)
                else:
                    notes.append(f"include-directory {raw!r} not found")
    elif tool == "dunst":
        drop_in = Path(str(primary) + ".d")
        if drop_in.is_dir():
            for child in sorted(drop_in.iterdir()):
                if child.is_file() and child not in files:
                    files.append(child)
    return files


def discover(
    tool: str,
    *,
    env: dict[str, str] | None = None,
    home: str | None = None,
    overrides: dict[str, str] | None = None,
) -> Discovery:
    """Locate one tool's config: the file to edit plus everything it includes."""
    if tool not in TOOLS:
        raise ValueError(f"unknown tool {tool!r}")

    notes: list[str] = []
    cands = candidates(tool, env, home)
    override = (overrides if overrides is not None else load_overrides(env, home)).get(tool)

    primary: Path | None = None
    if override:
        primary = Path(os.path.expanduser(override))
        notes.append("path set by hand in the app settings")
        if not primary.is_file():
            notes.append(f"the configured path does not exist: {primary}")
            return Discovery(tool, primary, False, cands, [], notes)
    else:
        for cand in cands:
            if cand.is_file():
                primary = cand
                break

    if primary is None or not primary.is_file():
        return Discovery(tool, primary, False, cands, [], notes + ["no config file found"])

    files = _include_chain(tool, primary, _home(env, home), notes, _env(env))
    return Discovery(tool, primary, True, cands, files, notes)


def discover_all(
    *, env: dict[str, str] | None = None, home: str | None = None
) -> dict[str, Discovery]:
    overrides = load_overrides(env, home)
    return {tool: discover(tool, env=env, home=home, overrides=overrides) for tool in TOOLS}
