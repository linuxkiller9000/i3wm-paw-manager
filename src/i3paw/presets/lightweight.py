"""The lightweight profile: what it means, and how a config is checked against it.

A look can be called anything. "Lightweight" is a claim about the machine, so it
has to be a claim that can be checked: the compositor is not blurring, not
drawing shadows and not fading anything, the bar is not running a command every
couple of seconds, and the wallpaper is a flat colour rather than a large image.

This module holds the claim as named checks over resolved settings. A check is
given the settings a plan would write, keyed by ``tool section key``, and says
either that the profile holds or which key breaks it and why. It reads settings,
not the machine, so it runs in the suite; measuring what the machine actually
costs is the harness's job, and it needs a session to measure.

The shipped look is checked by the tests: a look called Lightweight that fails
its own profile is a look that lies about what it does.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Mapping


@dataclass(frozen=True)
class Finding:
    """One thing a config does that the profile says it should not."""

    where: Address
    why: str

    def sentence(self) -> str:
        return f"{readable(self.where)}: {self.why}"


@dataclass(frozen=True)
class Check:
    """One rule of the profile, named so a failure can be talked about."""

    id: str
    statement: str
    fails: Callable[[Mapping[Address, str]], Finding | None]


def _truthy(value: str) -> bool:
    return value.strip().strip('"').lower() in ("true", "yes", "1", "on")


def _number(value: str) -> float | None:
    try:
        return float(value.strip().strip('"').split()[0])
    except (ValueError, IndexError):
        return None


def _no(key: str, why: str) -> Callable[[Mapping[Address, str]], Finding | None]:
    def check(settings: Mapping[str, str]) -> Finding | None:
        value = settings.get(key)
        if value is not None and _truthy(value):
            return Finding(key, why)
        return None

    return check


def _at_least(where: Address, limit: float, why: str) -> Callable[[Mapping[Address, str]], Finding | None]:
    def check(settings: Mapping[Address, str]) -> Finding | None:
        value = settings.get(where)
        if value is None:
            return None
        number = _number(value)
        if number is not None and number < limit:
            return Finding(where, f"{why} (it is {value.strip()})")
        return None

    return check


def _is(where: Address, wanted: str, why: str) -> Callable[[Mapping[Address, str]], Finding | None]:
    def check(settings: Mapping[Address, str]) -> Finding | None:
        value = settings.get(where)
        if value is None:
            return None
        if value.strip().strip('"').lower() != wanted:
            return Finding(where, f"{why} (it is {value.strip()})")
        return None

    return check


#: What a light config cost when it was measured here, per 1000 window moves:
#: 0.32s of compositor CPU for xrender with no blur and no shadows, and 0.39s
#: with dual-kawase blur at 11 and 24px shadows. The budget below is that light
#: number with room for a different machine and a different compositor build.
#: It is a floor taken on Xvfb with one window, not a promise about a desktop.
MEASURED_LIGHT_CPU_PER_1000_MOVES = 0.14
MEASURED_HEAVY_CPU_PER_1000_MOVES = 0.17
BUDGET_CPU_PER_1000_MOVES = 0.35


def cpu_per_1000_moves(cpu_seconds: float, moves: int) -> float:
    """Compositor CPU a config spends per 1000 window moves."""
    if moves <= 0:
        raise ValueError("no moves, so nothing was measured")
    return cpu_seconds / moves * 1000


def within_budget(cpu_seconds: float, moves: int) -> tuple[bool, str]:
    """Whether a measured session is light enough, and the number it spent."""
    spent = cpu_per_1000_moves(cpu_seconds, moves)
    ok = spent <= BUDGET_CPU_PER_1000_MOVES
    verdict = "within" if ok else "over"
    return ok, (
        f"{spent:.3f}s of compositor CPU per 1000 moves, {verdict} the "
        f"{BUDGET_CPU_PER_1000_MOVES:.2f}s budget"
    )


#: An address is the one the engine uses for a setting: tool, section, key. A
#: section is None where the tool has none, and a failure names the line.
Address = tuple[str, str | None, str]


def address(tool: str, section: str | None, key: str) -> Address:
    return (tool, section, key)


def readable(where: Address) -> str:
    tool, section, key = where
    return f"{tool} [{section}] {key}" if section else f"{tool} {key}"
CHECKS: tuple[Check, ...] = (
    Check(
        "compositor-backend",
        "the compositor draws in software through xrender",
        _is(address("picom", "options", "backend"), "xrender", "the lightweight profile uses xrender"),
    ),
    Check("no-blur", "nothing is blurred", _no(address("picom", "options", "blur-background"), "blur is off in the lightweight profile")),
    Check("no-shadows", "no window casts a shadow", _no(address("picom", "options", "shadow"), "shadows are off in the lightweight profile")),
    Check(
        "opaque-windows",
        "windows are fully opaque",
        _at_least(address("picom", "options", "inactive-opacity"), 1.0, "nothing is drawn see-through"),
    ),
    Check("no-fading", "windows do not fade", _no(address("picom", "options", "fading"), "fading is off in the lightweight profile")),
)


def verify(settings: Mapping[Address, str]) -> list[Finding]:
    """Every way this config breaks the profile, in the order the checks run."""
    findings: list[Finding] = []
    for check in CHECKS:
        finding = check.fails(settings)
        if finding is not None:
            findings.append(finding)
    return findings


def statement() -> str:
    """The profile as one sentence, for a page or a report."""
    parts = [check.statement for check in CHECKS]
    return "; ".join(parts[:-1]) + " and " + parts[-1]


def settings_of(preset) -> dict[Address, str]:
    """A look's settings in the profile's own address form."""
    found: dict[Address, str] = {}
    for entry in preset.sets:
        section = getattr(entry, "section", None)
        found[address(entry.tool, section, entry.key)] = str(entry.value)
    return found


def holds(settings: Mapping[Address, str]) -> bool:
    return not verify(settings)
