"""The sidecar: what a committed picture was made from, and whether it still is.

A render is not reproducible byte for byte, and ``docs/presets.md`` already says
so: a bar with a clock in it, a notification stamped with the time it was sent,
a compositor whose fades are somewhere different every capture. So the contract
is not "the picture is the same". It is:

* the picture was made from *this* candidate, by the hash of the directory;
* the picture was made by *this* renderer, by its version;
* the picture on disk is the one the sidecar describes, by the image's hash.

A fresh render is never compared with a committed one. What is compared is the
candidate and the renderer, which are the two things that make a picture stale
in the way that matters: the config changed and nobody re-rendered it.
"""

from __future__ import annotations

import hashlib
import json
import platform
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from ..config.atomic import write_bytes_atomic

SCHEMA = 1


def sha256_file(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 16), b""):
            digest.update(block)
    return digest.hexdigest()


def font_set_sha256(fonts: dict[str, str]) -> str:
    """A hash of the fonts this render used, as the machine resolved them."""
    digest = hashlib.sha256()
    for family in sorted(fonts):
        digest.update(f"{family}={fonts[family]}\n".encode("utf-8"))
    return digest.hexdigest()


@dataclass(frozen=True)
class Sidecar:
    candidate: str
    candidate_sha256: str
    renderer_version: str
    image: str
    image_sha256: str
    image_size: tuple[int, int]
    screen: tuple[int, int]
    rendered_at: str
    tools: dict[str, str] = field(default_factory=dict)
    fonts: dict[str, str] = field(default_factory=dict)
    font_set_sha256: str = ""
    annotations: tuple[str, ...] = ()
    timings_ms: dict[str, float] = field(default_factory=dict)
    nondeterminism: tuple[str, ...] = ()
    renderer_source_sha256: str = ""
    preset: str | None = None
    host: dict[str, str] = field(default_factory=dict)
    schema: int = SCHEMA

    # -- reading and writing ----------------------------------------------
    def to_json(self) -> dict:
        data = asdict(self)
        data["image_size"] = list(self.image_size)
        data["screen"] = list(self.screen)
        data["annotations"] = list(self.annotations)
        data["nondeterminism"] = list(self.nondeterminism)
        return data

    def write(self, path: str | Path) -> Path:
        target = Path(path)
        text = json.dumps(self.to_json(), indent=2, sort_keys=True) + "\n"
        write_bytes_atomic(target, text.encode("utf-8"))
        return target

    @classmethod
    def read(cls, path: str | Path) -> "Sidecar":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls.from_json(data)

    @classmethod
    def from_json(cls, data: dict) -> "Sidecar":
        known = {field_name for field_name in cls.__dataclass_fields__}
        clean = {key: value for key, value in data.items() if key in known}
        for key in ("image_size", "screen"):
            if key in clean:
                clean[key] = tuple(clean[key])
        for key in ("annotations", "nondeterminism"):
            if key in clean:
                clean[key] = tuple(clean[key])
        return cls(**clean)


def build(
    *,
    candidate_name: str,
    candidate_sha256: str,
    renderer_version: str,
    image_path: Path,
    screen: tuple[int, int],
    tools: dict[str, str],
    fonts: dict[str, str],
    annotations: tuple[str, ...],
    timings_ms: dict[str, float],
    nondeterminism: tuple[str, ...],
    renderer_source_sha256: str = "",
    preset: str | None = None,
) -> Sidecar:
    """Describe a picture that has just been written."""
    image = Path(image_path)
    with_image = _image_size(image)
    return Sidecar(
        candidate=candidate_name,
        candidate_sha256=candidate_sha256,
        renderer_version=renderer_version,
        image=image.name,
        image_sha256=sha256_file(image),
        image_size=with_image,
        screen=screen,
        rendered_at=datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        tools=tools,
        fonts=fonts,
        font_set_sha256=font_set_sha256(fonts),
        annotations=annotations,
        timings_ms=timings_ms,
        nondeterminism=nondeterminism,
        renderer_source_sha256=renderer_source_sha256,
        preset=preset,
        host={
            "system": platform.system(),
            "release": platform.release(),
            "machine": platform.machine(),
        },
    )


def _image_size(path: Path) -> tuple[int, int]:
    """The picture's own size, read from its header rather than from the run."""
    from PySide6.QtGui import QImage

    image = QImage(str(path))
    if image.isNull():
        return (0, 0)
    return (image.width(), image.height())


# -- the contract ----------------------------------------------------------


def staleness(
    sidecar: Sidecar,
    *,
    candidate_sha256: str,
    renderer_version: str,
    image_path: Path | None = None,
) -> tuple[str, ...]:
    """Everything wrong with this picture, as sentences, or nothing at all."""
    out: list[str] = []
    if sidecar.candidate_sha256 != candidate_sha256:
        out.append(
            f"the candidate changed since this render: the picture was made from "
            f"{sidecar.candidate_sha256[:12]}, the directory hashes to {candidate_sha256[:12]} now"
        )
    if sidecar.renderer_version != renderer_version:
        out.append(
            f"the renderer changed: this picture was made by version {sidecar.renderer_version}, "
            f"the renderer is version {renderer_version} now"
        )
    image = image_path or Path(image_path or "")
    if image_path is not None:
        if not image.is_file():
            out.append(f"the picture is missing: {image.name} is not there")
        else:
            actual = sha256_file(image)
            if actual != sidecar.image_sha256:
                out.append(
                    f"{image.name} is not the picture the sidecar describes: "
                    f"the file hashes to {actual[:12]}, the sidecar says {sidecar.image_sha256[:12]}"
                )
    return tuple(out)


def check_pair(render_json: Path, *, candidate_sha256: str, renderer_version: str) -> tuple[str, ...]:
    """Check a committed sidecar and the picture beside it."""
    render_json = Path(render_json)
    if not render_json.is_file():
        return (f"no sidecar at {render_json.name}: this candidate has never been rendered",)
    sidecar = Sidecar.read(render_json)
    image = render_json.with_suffix(".png")
    if sidecar.image != image.name:
        return (
            f"{render_json.name} describes {sidecar.image}, not {image.name}: "
            "the sidecar and the picture are not a pair",
        )
    return staleness(
        sidecar,
        candidate_sha256=candidate_sha256,
        renderer_version=renderer_version,
        image_path=image,
    )
