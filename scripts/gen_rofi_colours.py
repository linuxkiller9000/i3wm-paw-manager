"""Generate the colour names rofi accepts, from rofi's own table.

Run it when rofi's colour table changes, not at install time:

    python3 scripts/gen_rofi_colours.py --source /path/to/rofi/source/css-colors.c

The source is ``source/css-colors.c`` in the rofi tree. The output is committed,
so the app never needs the network or a rofi checkout at runtime, and the diff
is reviewable line by line.

The list matters because of how rofi's lexer treats a bare word in a property
value: ``{COLOR_NAME}`` matches any run of letters and then ``REJECT``s unless
the word is in this table, and a value with no matching rule stops the scanner.
So ``background-color: red`` parses and ``background-color: background`` does
not, which is the difference between a colour and a variable (``var(background)``
or ``@background``).
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

ENTRY_RE = re.compile(r'\{\.name\s*=\s*"([^"]+)"')

HEADER = '''"""The colour names rofi accepts, generated from rofi's own table.

Do not edit by hand: run ``scripts/gen_rofi_colours.py --source css-colors.c``.

Generated from {source}, {count} names.
"""

from __future__ import annotations

NAMES: tuple[str, ...] = (
{names})

#: A case-insensitive alternation of every name, for a validation pattern.
PATTERN = "(?i:" + "|".join(NAMES) + ")"


def known(name: str) -> bool:
    """True when rofi reads this word as a colour name."""
    wanted = name.casefold()
    return any(item.casefold() == wanted for item in NAMES)
'''


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, help="path to rofi's source/css-colors.c")
    parser.add_argument("--out", default=str(Path(__file__).resolve().parents[1] / "src" / "i3paw" / "schema" / "rofi_colours.py"))
    args = parser.parse_args(argv)

    text = Path(args.source).read_text(encoding="utf-8")
    names = ENTRY_RE.findall(text)
    if not names:
        raise SystemExit(f"no colour names found in {args.source}")
    # One per line, alphabetical, so the diff of a rofi update is readable.
    names = sorted(set(names), key=str.casefold)
    body = "".join(f'    "{name}",\n' for name in names)
    out = Path(args.out)
    out.write_text(HEADER.format(source=Path(args.source).name, count=len(names), names=body), encoding="utf-8")
    print(f"{len(names)} names written to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
