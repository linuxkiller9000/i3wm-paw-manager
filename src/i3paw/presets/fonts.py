"""Is a font family actually installed?

The obvious check does not work. ``fc-match`` never fails: a family that is not
there and a family that does not exist at all both come back as DejaVu Sans, so
"did it exit 0" answers nothing. What works is comparing: ask for the family,
read the family that came back, and treat a mismatch as missing.

That is the whole gate. A family that is present resolves to itself; one that is
missing resolves to something else, and the caller leaves the setting alone and
says which family was missing.
"""

from __future__ import annotations

import shutil
import subprocess


def _fc_match(family: str) -> str | None:
    """The family fontconfig resolves this name to, or None if it cannot ask."""
    exe = shutil.which("fc-match")
    if not exe:
        return None
    try:
        proc = subprocess.run(
            [exe, "-f", "%{family}", family], capture_output=True, text=True, timeout=10
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    # a font can list several families: "Inter, Inter SemiBold"
    return proc.stdout.split(",")[0].strip() or None


def installed(family: str) -> bool:
    """Whether fontconfig resolves this family to itself."""
    resolved = _fc_match(family)
    if resolved is None:
        return False
    return resolved.casefold() == family.strip().casefold()


def reason(family: str) -> str | None:
    """None when the family is there, else the sentence saying why it is not."""
    resolved = _fc_match(family)
    if resolved is None:
        return f"fontconfig is not available, so {family} cannot be checked"
    if resolved.casefold() == family.strip().casefold():
        return None
    return f"{family} is not installed (fontconfig would use {resolved})"
