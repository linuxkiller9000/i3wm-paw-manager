"""The two pictures the renderer draws itself: the backdrop and the strip.

Both are drawn with Qt into an image, offscreen, so neither needs a window
manager and neither is part of the desktop the picture shows. That distinction
matters: the backdrop is a real wallpaper set on the X root window, so gaps,
shadows, opacity and blur are judged against the same surface for every look.
The strip is added to the capture afterwards and says so on itself, because a
picture that quietly contains notes looks like a desktop that contains them.

What the strip cannot do is make a missing thing present. It only makes it
impossible to miss.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

# A neutral backdrop: greys only, so a look's own colours are the only colour in
# the picture, and a grid, so blur and opacity have something to act on. Nothing
# here is a look's own wallpaper: a different backdrop per look would make two
# pictures incomparable, which is the one thing a preview cannot afford.
BACKDROP_TOP = "#2c2f33"
BACKDROP_BOTTOM = "#191b1e"
BACKDROP_GRID = "#3a3e44"
BACKDROP_GLOW = "#4a5058"

STRIP_BACKGROUND = "#0d0e10"
STRIP_EDGE = "#f9e2af"
STRIP_TITLE = "#f9e2af"
LEVEL_COLOURS = {
    "note": "#a6adc8",
    "warn": "#f9e2af",
    "bad": "#f38ba8",
    "ok": "#a6e3a1",
}

NOTE = "note"
WARN = "warn"
BAD = "bad"
OK = "ok"


def _app():
    """A Qt application for painting, offscreen when the window is not running.

    QPainter on an image needs a font database, and a font database needs an
    application object. The app's own window is one when it is open; a render
    from a script gets an offscreen one.
    """
    from PySide6.QtGui import QGuiApplication

    app = QGuiApplication.instance()
    if app is not None:
        return app
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    return QGuiApplication([])


def make_backdrop(path: str | Path, size: tuple[int, int]) -> Path:
    """Draw the neutral wallpaper every render shares, and write it as a PNG."""
    _app()
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPen, QRadialGradient

    width, height = size
    image = QImage(width, height, QImage.Format_RGB32)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.Antialiasing, True)

    gradient = QLinearGradient(QPointF(0, 0), QPointF(width, height))
    gradient.setColorAt(0.0, QColor(BACKDROP_TOP))
    gradient.setColorAt(1.0, QColor(BACKDROP_BOTTOM))
    painter.fillRect(0, 0, width, height, gradient)

    glow = QRadialGradient(QPointF(width * 0.22, height * 0.18), max(width, height) * 0.55)
    glow.setColorAt(0.0, QColor(BACKDROP_GLOW))
    glow.setColorAt(1.0, QColor(0, 0, 0, 0))
    painter.setOpacity(0.35)
    painter.fillRect(0, 0, width, height, glow)
    painter.setOpacity(1.0)

    painter.setPen(QPen(QColor(BACKDROP_GRID), 1))
    for x in range(0, width, 64):
        painter.drawLine(x, 0, x, height)
    for y in range(0, height, 64):
        painter.drawLine(0, y, width, y)

    painter.end()
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    if not image.save(str(target), "PNG"):
        raise OSError(f"could not write the backdrop to {target}")
    return target


@dataclass(frozen=True)
class Line:
    """One line of the strip, and how loudly it should read."""

    level: str
    text: str


def annotate(
    capture: str | Path,
    out: str | Path,
    *,
    title: str,
    lines: tuple[Line, ...],
    caption: str = "",
    inset: Path | None = None,
    inset_label: str = "",
    max_share: float = 0.26,
) -> int:
    """Put the strip under the capture and write the finished picture.

    Returns the strip's height, so the sidecar can record how much of the
    picture is annotation rather than desktop.
    """
    _app()
    from PySide6.QtCore import QRect, Qt
    from PySide6.QtGui import QColor, QFont, QFontMetrics, QImage, QPainter, QPen

    shot = QImage(str(capture))
    if shot.isNull():
        raise OSError(f"could not read the capture at {capture}")
    width, height = shot.width(), shot.height()

    body = QFont("monospace")
    body.setPixelSize(13)
    body.setStyleHint(QFont.Monospace)
    heading = QFont()
    heading.setPixelSize(14)
    heading.setBold(True)

    metrics = QFontMetrics(body)
    line_height = metrics.height() + 3
    pad = 12
    title_height = QFontMetrics(heading).height() + 6
    inset_width = 176 if inset is not None else 0
    limit = int(height * max_share)
    room = max(1, (limit - title_height - pad * 2) // line_height)
    shown = list(lines)
    hidden = 0
    if len(shown) > room:
        hidden = len(shown) - (room - 1)
        shown = shown[: room - 1]
    strip_height = pad * 2 + title_height + line_height * (len(shown) + (1 if hidden else 0))
    strip_height = max(strip_height, 56)

    canvas = QImage(width, height + strip_height, QImage.Format_RGB32)
    canvas.fill(QColor(STRIP_BACKGROUND))
    painter = QPainter(canvas)
    painter.setRenderHint(QPainter.Antialiasing, True)
    painter.setRenderHint(QPainter.TextAntialiasing, True)
    painter.drawImage(0, 0, shot)

    painter.fillRect(QRect(0, height, width, strip_height), QColor(STRIP_BACKGROUND))
    painter.fillRect(QRect(0, height, width, 3), QColor(STRIP_EDGE))

    painter.setFont(heading)
    painter.setPen(QColor(STRIP_TITLE))
    painter.drawText(
        QRect(pad, height + pad - 2, width - pad * 2 - inset_width, title_height),
        int(Qt.AlignLeft | Qt.AlignVCenter),
        title,
    )
    if caption:
        painter.setFont(body)
        painter.setPen(QColor(LEVEL_COLOURS[NOTE]))
        painter.drawText(
            QRect(pad, height + pad - 2, width - pad * 2 - inset_width, title_height),
            int(Qt.AlignRight | Qt.AlignVCenter),
            caption,
        )

    painter.setFont(body)
    text_width = width - pad * 2 - inset_width
    y = height + pad + title_height
    for line in shown:
        painter.setPen(QColor(LEVEL_COLOURS.get(line.level, LEVEL_COLOURS[NOTE])))
        painter.drawText(
            QRect(pad, y, text_width, line_height),
            int(Qt.AlignLeft | Qt.AlignVCenter),
            metrics.elidedText(line.text, Qt.ElideRight, text_width),
        )
        y += line_height
    if hidden:
        painter.setPen(QColor(LEVEL_COLOURS[NOTE]))
        painter.drawText(
            QRect(pad, y, text_width, line_height),
            int(Qt.AlignLeft | Qt.AlignVCenter),
            f"and {hidden} more in the sidecar beside this picture",
        )

    if inset is not None:
        art = QImage(str(inset))
        if not art.isNull():
            box_width = inset_width - pad
            box_height = max(24, strip_height - pad * 2 - 14)
            scaled = art.scaled(box_width, box_height, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            x = width - pad - scaled.width()
            top = height + pad
            painter.drawImage(x, top, scaled)
            painter.setPen(QPen(QColor("#585b70"), 1))
            painter.drawRect(QRect(x, top, scaled.width(), scaled.height()))
            painter.setFont(body)
            painter.setPen(QColor(LEVEL_COLOURS[NOTE]))
            label = QFontMetrics(body).elidedText(inset_label, Qt.ElideMiddle, scaled.width())
            painter.drawText(
                QRect(x, top + scaled.height() + 2, scaled.width(), 12),
                int(Qt.AlignLeft | Qt.AlignVCenter),
                label,
            )

    painter.end()
    target = Path(out)
    target.parent.mkdir(parents=True, exist_ok=True)
    if not canvas.save(str(target), "PNG"):
        raise OSError(f"could not write the picture to {target}")
    return strip_height
