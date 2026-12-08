#!/usr/bin/env python3
"""Materialise every shipped look into a preview candidate, and record the hashes.

    scripts/make-candidates.py                 # every shipped look
    scripts/make-candidates.py flat nord       # named ones

A candidate is a plain directory of configs; the renderer's input. This script
is the bridge from a look to that directory, and it goes through the same
engine and the same adapters the app uses, so a preview shows what applying the
look would actually write, not what someone typed into a preview by hand.

What it does to the base candidate, and why:

* it starts from ``previews/candidates/mocha`` because that is the one complete
  desktop here: an i3 config, a bar, a notifier and a compositor;
* it drops the base's ``backend`` line before applying the look, because a look
  names no backend and the adapter then writes the one this picom advertises.
  Without that the candidate would carry glx, which a build without GL refuses;
* it deletes the ``.bak`` files the write leaves behind, because they are not
  part of the candidate and would change its hash.

``previews/looks.json`` is the tie between a look file and its picture: the
look's own sha256, the candidate's sha256 and the renderer version. The test in
``tests/test_render.py`` compares all three, so changing a look without
rendering its preview fails the build instead of shipping a picture that lies.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from i3paw.assets.gate import AssetGate  # noqa: E402
from i3paw.config.backup import Guard  # noqa: E402
from i3paw.config.paths import Discovery  # noqa: E402
from i3paw.presets import store  # noqa: E402
from i3paw.presets.adapters.dunst import DunstAdapter  # noqa: E402
from i3paw.presets.adapters.i3 import I3Adapter  # noqa: E402
from i3paw.presets.adapters.picom import PicomAdapter  # noqa: E402
from i3paw.presets.adapters.polybar import PolybarAdapter  # noqa: E402
from i3paw.presets.engine import build  # noqa: E402
from i3paw.presets.gtk_adapter import GtkAdapter  # noqa: E402
from i3paw.presets.terminal_adapter import TerminalAdapter  # noqa: E402
from i3paw.render import (  # noqa: E402
    RENDERER_VERSION,
    SKIPPED_ASSETS,
    candidates_dir,
    discover_candidates,
    previews_root,
)
from i3paw.render.sidecar import sha256_file  # noqa: E402
from i3paw.tools.alacritty import AlacrittySession  # noqa: E402
from i3paw.tools.dunst import DunstSession  # noqa: E402
from i3paw.tools.gtk import GtkSession  # noqa: E402
from i3paw.tools.i3 import I3Session  # noqa: E402
from i3paw.tools.picom import PicomSession  # noqa: E402
from i3paw.tools.polybar import PolybarSession  # noqa: E402
from i3paw.tools.rofi import RofiAdapter, RofiSession  # noqa: E402

BASE = "mocha"
TOOLS = (
    ("i3", "i3/config", I3Session, I3Adapter),
    ("picom", "picom/picom.conf", PicomSession, PicomAdapter),
    ("polybar", "polybar/config.ini", PolybarSession, PolybarAdapter),
    ("dunst", "dunst/dunstrc", DunstSession, DunstAdapter),
)


def drop_backend(conf: Path) -> None:
    """A look names no backend; the adapter adds the one this picom advertises."""
    if not conf.exists():
        return
    kept = [
        line
        for line in conf.read_text(encoding="utf-8").splitlines(True)
        if not line.strip().startswith("backend")
    ]
    conf.write_text("".join(kept), encoding="utf-8")


def materialise(look, where: Path) -> int:
    guard = Guard(data_root=Path(tempfile.mkdtemp()), git=False)
    adapters = {}
    for tool, relative, session_class, adapter_class in TOOLS:
        path = where / relative
        if not path.exists():
            adapters[tool] = adapter_class(None, guard)
            continue
        discovery = Discovery(tool=tool, primary=path, exists=True, files=[path])
        adapters[tool] = adapter_class(session_class(discovery, guard), guard)
    # the terminal is the one component whose file the renderer draws with,
    # so it is written the same way the app would write it
    alacritty = where / "alacritty" / "alacritty.toml"
    if alacritty.exists():
        env = {"HOME": str(where)}
        adapters["terminal"] = TerminalAdapter(
            env=env,
            home=str(where),
            guard=guard,
            alacritty=AlacrittySession(
                Discovery(tool="alacritty", primary=alacritty, exists=True, files=[alacritty]),
                guard,
                env=env,
                home=str(where),
            ),
        )
    # rofi and GTK are the two components the renderer draws with, so they are
    # written here as well: a candidate that carries no launcher theme and no
    # theme name is a picture with no launcher and no GTK half in it, which is
    # exactly what the previews were until now.
    #
    # The environment is this machine's, with HOME moved into the candidate: the
    # themes a look names are looked up where the render will look for them, so
    # a name that resolves here is a name the picture can draw.
    env = {**os.environ, "HOME": str(where)}
    gate = AssetGate(env=env, home=str(where))
    rofi_config = where / "rofi" / "config.rasi"
    if rofi_config.exists():
        adapters["rofi"] = RofiAdapter(
            RofiSession(
                Discovery(tool="rofi", primary=rofi_config, exists=True, files=[rofi_config]),
                guard,
                env=env,
                home=str(where),
            )
        )
    gtk_config = where / "gtk" / "settings.ini"
    if gtk_config.exists():
        gtk = GtkAdapter(GtkSession(path=gtk_config, guard=guard, env=env, home=str(where)))
        # one adapter, three names: the theme, the icon theme and the cursor
        # theme are the same settings.ini, and the engine looks an asset up by
        # the component it belongs to.
        for name in ("gtk", "icons", "cursors"):
            adapters[name] = gtk
    # the gate answers "is this theme, icon set or cursor theme installed", and
    # it reads the environment the render runs in: a candidate is made for the
    # machine that will draw it, and an asset that is not here is skipped with
    # the sentence the strip repeats, rather than written as a name that would
    # land nowhere.
    outcome = build(look.preset, adapters, font_reason=lambda family: None, gate=gate)
    written = 0
    for plan in outcome.plans:
        if plan.changed:
            adapters[plan.adapter].write(plan)
            written += 1
    for junk in where.rglob("*.bak"):
        junk.unlink()
    # what the look asked for and this machine could not give it. A candidate
    # holds only what was written, so without this the strip can name the
    # fallback but never the theme the look actually names.
    words = {"gtk-theme": "gtk", "icon-theme": "icons", "cursor-theme": "cursors"}
    missing = [
        f"{words[entry.change.kind]}: {entry.change.name}"
        for entry in outcome.skipped
        if getattr(entry.change, "kind", "") in words
    ]
    (where / SKIPPED_ASSETS).write_text(
        "".join(f"{line}\n" for line in missing), encoding="utf-8"
    )
    return written


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    looks = list(store.shipped_looks())
    if argv:
        wanted = set(argv)
        looks = [look for look in looks if look.id in wanted]
        missing = wanted - {look.id for look in looks}
        if missing:
            print(f"no look called {', '.join(sorted(missing))}", file=sys.stderr)
            return 2
    root = candidates_dir()
    base = root / BASE
    if not base.exists():
        print(f"the base candidate {BASE} is not there", file=sys.stderr)
        return 2
    for look in looks:
        where = root / look.id
        if where.exists():
            shutil.rmtree(where)
        shutil.copytree(base, where)
        drop_backend(where / "picom" / "picom.conf")
        written = materialise(look, where)
        print(f"{look.id}: {written} file(s) written")
    # The tie between a look file and its picture, written after every run so it
    # always describes what is on disk now.
    found = {candidate.name: candidate for candidate in discover_candidates(root)}
    record = {
        "renderer": RENDERER_VERSION,
        "base": BASE,
        "looks": {
            look.id: {
                "look_sha256": sha256_file(look.path),
                "candidate_sha256": found[look.id].sha256() if look.id in found else "",
                "render": f"previews/renders/{look.id}.png",
                "sidecar": f"previews/renders/{look.id}.json",
            }
            for look in looks
        },
    }
    path = previews_root() / "looks.json"
    path.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
