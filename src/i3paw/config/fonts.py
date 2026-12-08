"""Whether a font family is really installed, and the one check that can tell.

``fc-match`` never fails. Asked for a family this machine does not have, it
answers with the family it would use instead:

    $ fc-match -f '%{family}|%{file}\\n' "Inter"
    DejaVu Sans|/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf
    $ fc-match -f '%{family}|%{file}\\n' "Definitely Not A Real Font Name"
    DejaVu Sans|/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf

So the answer alone proves nothing, and the check is the comparison: resolve the
requested family, then compare the family that came back with the family that was
asked for, case-insensitively, first family of the pattern. A mismatch is a
missing font. One subprocess, offline, no network and no font cache of our own.

This is the gate for every family the app writes, in every component that names
one, which is why it lives beside ``paths`` and not inside the terminal code.
"""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass

FC_MATCH = "fc-match"

# fontconfig's generic aliases always resolve to something, and naming one is
# not naming a family the machine might not have.
GENERIC = frozenset(
    {"monospace", "sans-serif", "serif", "cursive", "fantasy", "system-ui", "emoji", "math"}
)


@dataclass(frozen=True)
class FontStatus:
    """What the check found for one family."""

    family: str
    installed: bool
    resolved: str = ""
    file: str = ""
    reason: str = ""

    @property
    def note(self) -> str:
        """The sentence to show beside the setting."""
        if self.installed:
            if self.reason:
                return self.reason
            return f"{self.family} is installed"
        return f"{self.family} is not installed: {self.reason}"


def fc_match_binary() -> str | None:
    return shutil.which(FC_MATCH)


def normalise(family: str) -> str:
    return " ".join(family.replace('"', "").replace("'", "").split()).lower()


def check(
    family: str,
    *,
    binary: str | None = None,
    runner=None,
    timeout: float = 5.0,
) -> FontStatus:
    """Is ``family`` installed? ``binary`` and ``runner`` exist for the tests."""
    name = (family or "").strip()
    if not name:
        return FontStatus(name, False, reason="no family was named")
    if normalise(name) in GENERIC:
        return FontStatus(name, True, resolved=name, reason=f"{name} is a generic family")

    exe = binary if binary is not None else fc_match_binary()
    if not exe:
        return FontStatus(
            name,
            False,
            reason="fc-match is not installed, so a family cannot be checked",
        )
    run = runner or subprocess.run
    try:
        proc = run(
            [exe, "-f", "%{family}|%{file}\n", name],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except (OSError, subprocess.SubprocessError) as error:
        return FontStatus(name, False, reason=f"fc-match could not be run: {error}")

    if getattr(proc, "returncode", 0) != 0:
        message = (proc.stderr or proc.stdout or "").strip() or f"exit {proc.returncode}"
        return FontStatus(name, False, reason=f"fc-match failed: {message}")

    first = (proc.stdout or "").strip().splitlines()
    if not first:
        return FontStatus(name, False, reason="fc-match answered with nothing")
    resolved_family, _, path = first[0].partition("|")
    resolved_family = resolved_family.strip()
    if not resolved_family:
        return FontStatus(name, False, reason="fc-match answered with no family")
    got = normalise(resolved_family.split(",")[0])
    if got != normalise(name):
        return FontStatus(
            name,
            False,
            resolved=resolved_family,
            file=path.strip(),
            reason=f"fc-match resolved it to {resolved_family.split(',')[0].strip()}",
        )
    return FontStatus(name, True, resolved=resolved_family, file=path.strip())


def check_many(families, **kwargs) -> dict[str, FontStatus]:
    return {family: check(family, **kwargs) for family in families if (family or "").strip()}


def may_write(status: FontStatus) -> tuple[bool, str]:
    """Whether the family may be written, and the sentence when it may not."""
    if status.installed:
        return True, ""
    return False, (
        f"{status.family} was left alone: {status.reason}"
    )


__all__ = ["FC_MATCH", "GENERIC", "FontStatus", "check", "check_many", "fc_match_binary", "may_write", "normalise"]
