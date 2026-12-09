#!/usr/bin/env python3
"""Capture a window at its laid-out size, and refuse to capture it before that.

A window grabbed too early is worse than no picture: the scroll content has not
been laid out yet, so rows sit on top of each other and a page that is fine
looks broken. This helper waits for the layout to report itself rather than
sleeping for a tuned number of milliseconds:

* ``settle()`` activates the layout, processes events, and keeps going until the
  widget's size and its child layouts' geometries stop changing between frames,
  with a deadline. It returns the number of frames it took.
* ``check()`` refuses a capture while the content is still taller than its
  viewport with the scroll area claiming to be resized, which is the signature
  of an unlaid-out scroll body.

Usage::

    from shot_page import capture
    capture(page, "/downloads/rules.png", size=(1000, 700))

Run the same code from a test with ``QT_QPA_PLATFORM=offscreen``.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

FRAME_MS = 16
DEADLINE_FRAMES = 120  # about two seconds of frames


class Unsettled(RuntimeError):
    """A window was still moving when the deadline ran out."""


def _geometry(widget) -> tuple:
    layout = widget.layout()
    parts = [widget.size().width(), widget.size().height()]
    if layout is not None:
        for index in range(layout.count()):
            item = layout.itemAt(index)
            child = item.widget() if item is not None else None
            if child is not None:
                parts.extend([child.x(), child.y(), child.width(), child.height()])
    return tuple(parts)


def settle(app, widget, deadline_frames: int = DEADLINE_FRAMES) -> int:
    """Process events until the window's geometry stops changing."""
    layout = widget.layout()
    if layout is not None:
        layout.activate()
    previous = None
    for frame in range(deadline_frames):
        app.processEvents()
        time.sleep(FRAME_MS / 1000)
        app.processEvents()
        current = _geometry(widget)
        if current == previous:
            return frame
        previous = current
    raise Unsettled(f"the window was still moving after {deadline_frames} frames")


def overlaps(widget) -> list[str]:
    """Where two children of one layout sit on top of each other, if anywhere.

    This is the symptom a capture taken too early shows: the window has sizes but
    its children have not been placed yet, so a row lands on the row above. Sizes
    alone do not catch it, because Qt gives the scroll body its full height
    straight away; it is the children's positions that stay behind.

    Only children of the same layout are compared, since a child's geometry is
    in its parent's coordinates.
    """
    problems: list[str] = []
    top = widget.layout()
    if top is None:
        return problems
    seen: set[int] = set()
    stack = [top]
    while stack:
        current = stack.pop()
        if id(current) in seen:
            continue
        seen.add(id(current))
        boxes: list[tuple[int, int, int, int, str]] = []
        for index in range(current.count()):
            item = current.itemAt(index)
            if item is None:
                continue
            child = item.widget()
            if child is not None:
                if not child.isHidden():
                    box = child.geometry()
                    boxes.append(
                        (
                            box.x(),
                            box.x() + box.width(),
                            box.y(),
                            box.y() + box.height(),
                            type(child).__name__,
                        )
                    )
                if child.layout() is not None:
                    stack.append(child.layout())
            elif item.layout() is not None:
                stack.append(item.layout())
        for index, (left, right, top_edge, bottom_edge, name) in enumerate(boxes):
            for other_left, other_right, other_top, other_bottom, other in boxes[index + 1:]:
                across = left < other_right and other_left < right
                down = top_edge < other_bottom and other_top < bottom_edge
                if across and down:
                    problems.append(
                        f"{name} at {left},{top_edge} overlaps {other} at {other_left},{other_top}"
                    )
    return problems


def check(widget) -> None:
    """Refuse a picture of a window whose children have not been placed yet."""
    problems = overlaps(widget)
    if problems:
        raise Unsettled(
            "the window has not been laid out: " + problems[0] + " (settle it before capturing)"
        )


def capture(widget, path: str | Path, *, size: tuple[int, int] | None = None) -> int:
    """Show, settle, check, then save. Returns the frames the settle took."""
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication(sys.argv)
    if size is not None:
        widget.resize(*size)
    widget.show()
    frames = settle(app, widget)
    check(widget)
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    widget.grab().save(str(target))
    return frames


if __name__ == "__main__":
    raise SystemExit("import this module from a capture script")
