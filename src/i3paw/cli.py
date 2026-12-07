"""``i3paw doctor``: what the app can see, without changing anything.

Read-only on purpose. It reports where each config was found, what else that
config pulls in, whether a ``.bak`` exists, and how much history is recorded.
It never creates a backup, a repo or a directory.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .config import paths
from .config.backup import Guard


def _history_count(guard: Guard, path: Path) -> int:
    try:
        return len(guard.history(path))
    except Exception:
        return 0


def doctor(*, env: dict[str, str] | None = None, home: str | None = None) -> dict:
    data_root = paths.xdg_data_home(env, home) / "i3paw"
    repo_exists = (data_root / "backup" / ".git").is_dir()
    guard = Guard(data_root=data_root, git=True) if repo_exists else None

    found = paths.discover_all(env=env, home=home)
    report: dict[str, dict] = {}
    for tool, discovery in found.items():
        entry: dict[str, object] = {
            "path": str(discovery.primary) if discovery.primary else None,
            "exists": discovery.exists,
            "files": [str(p) for p in discovery.files],
            "notes": discovery.notes,
        }
        if discovery.exists and discovery.primary is not None:
            bak = Guard.bak_path(discovery.primary)
            entry["bak"] = str(bak) if bak.is_file() else None
            entry["history"] = _history_count(guard, discovery.primary) if guard else 0
        else:
            entry["bak"] = None
            entry["history"] = 0
            entry["searched"] = [str(p) for p in discovery.candidates]
        report[tool] = entry

    return {
        "data_root": str(data_root),
        "git": guard.git_enabled if guard else None,
        "configs": report,
    }


def _print_human(report: dict) -> None:
    print(f"data root: {report['data_root']}")
    for tool, entry in report["configs"].items():
        state = "found" if entry["exists"] else "NOT FOUND"
        print(f"\n{tool}: {state}")
        print(f"  path:    {entry['path']}")
        if entry["exists"]:
            for extra in entry["files"][1:]:
                print(f"  include: {extra}")
            print(f"  backup:  {entry['bak'] or 'none yet'}")
            print(f"  history: {entry['history']} recorded change(s)")
        else:
            for candidate in entry.get("searched", []):
                print(f"  looked:  {candidate}")
        for note in entry["notes"]:
            print(f"  note:    {note}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="i3paw", description="i3paw config manager")
    parser.add_argument(
        "command",
        nargs="?",
        default="doctor",
        choices=["doctor", "ui"],
        help="what the app can see (read only), or ui to open the window",
    )
    parser.add_argument("--json", action="store_true", help="machine readable output")
    args = parser.parse_args(argv)

    if args.command == "ui":
        from .ui import main as ui_main

        return ui_main([])

    report = doctor()
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        _print_human(report)
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
