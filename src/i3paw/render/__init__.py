"""The preview renderer: a real desktop, in a throwaway X server, captured.

The picture is rendered, never drawn. What the renderer does draw itself is the
strip under it, which says so, and the neutral backdrop every render shares so
two looks can be compared.

The input is a plain directory of configs (:mod:`i3paw.render.candidate`), not
a preset: the preset engine is a separate piece of work, and when it lands it
writes a candidate directory and nothing here changes.

What a render cannot show, and the strip says so instead of pretending:
anything with time in it (hover, focus transitions, fades, animations),
multi-monitor layouts, his own wallpaper unless a candidate ships one, GTK4 and
libadwaita apps unless one is installed, Qt apps, browsers, and per-app rules.
"""

from .candidate import SKIPPED_ASSETS, Candidate, discover_candidates
from .detect import Detection, component_label, detect
from .harness import (
    RENDERER_VERSION,
    SCREEN,
    RenderFailed,
    RenderResult,
    RenderUnavailable,
    candidates_dir,
    previews_root,
    render_all,
    render_candidate,
    renderer_source_sha256,
    renders_dir,
)
from .sidecar import Sidecar, check_pair, sha256_file, staleness

__all__ = [
    "Candidate",
    "Detection",
    "RENDERER_VERSION",
    "RenderFailed",
    "RenderResult",
    "RenderUnavailable",
    "SKIPPED_ASSETS",
    "SCREEN",
    "Sidecar",
    "candidates_dir",
    "check_pair",
    "component_label",
    "detect",
    "discover_candidates",
    "previews_root",
    "render_all",
    "render_candidate",
    "renderer_source_sha256",
    "renders_dir",
    "sha256_file",
    "staleness",
]
