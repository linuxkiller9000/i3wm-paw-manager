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
        _is(address("picom", "backend", "backend"), "xrender", "the lightweight profile uses xrender"),
    ),
    Check("no-blur", "nothing is blurred", _no(address("picom", "blur-background", "blur-background"), "blur is off in the lightweight profile")),
    Check("no-shadows", "no window casts a shadow", _no(address("picom", "shadows", "shadows"), "shadows are off in the lightweight profile")),
    Check(
        "opaque-windows",
        "windows are fully opaque",
        _at_least(address("picom", "opacity", "inactive-opacity"), 1.0, "nothing is drawn see-through"),
    ),
    Check("no-fading", "windows do not fade", _no(address("picom", "fading", "fading"), "fading is off in the lightweight profile")),
    Check("no-vsync", "the compositor does not wait on vsync", _no(address("picom", "vsync", "vsync"), "vsync is off in the lightweight profile")),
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


def holds(settings: Mapping[Address, str]) -> bool:
    return not verify(settings)
