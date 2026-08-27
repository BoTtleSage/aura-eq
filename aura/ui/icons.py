"""Line icons drawn from inline SVG, tinted at request time.

Keeping the sources inline means no asset files to ship and a single
place to restyle the whole set.  Pixmaps are cached per size/colour and
rendered at the device pixel ratio so they stay crisp on scaled displays.
"""
from __future__ import annotations

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

# 24x24 viewBox, stroked (not filled), so one weight suits every size.
_BODIES: dict[str, str] = {
    "game": (
        '<rect x="2.2" y="7" width="19.6" height="10" rx="5"/>'
        '<path d="M6.6 10.4v3.2M5 12h3.2"/>'
        '<circle cx="16.2" cy="10.9" r="0.9"/>'
        '<circle cx="18.4" cy="13.4" r="0.9"/>'
    ),
    "movie": (
        '<rect x="2.8" y="7.4" width="18.4" height="12.8" rx="2"/>'
        '<path d="M2.8 11.9h18.4"/>'
        '<path d="M7.2 7.4 9.4 11.9M12 7.4l2.2 4.5M16.8 7.4l2.2 4.5"/>'
    ),
    "music": (
        '<path d="M9.4 17.4V5.6l10.4-1.9v11.6"/>'
        '<circle cx="6.6" cy="17.6" r="2.8"/>'
        '<circle cx="17" cy="15.4" r="2.8"/>'
    ),
    "voice": (
        '<circle cx="8.6" cy="8.2" r="3.3"/>'
        '<path d="M2.8 19.6c0-3.1 2.6-5.2 5.8-5.2s5.8 2.1 5.8 5.2"/>'
        '<path d="M17.3 8.4a3.6 3.6 0 0 1 0 5.2"/>'
        '<path d="M20 5.8a7.4 7.4 0 0 1 0 10.4"/>'
    ),
    "ds": (
        '<circle cx="12" cy="12" r="2.1"/>'
        '<path d="M7.6 8.8a6.2 6.2 0 0 0 0 6.4"/>'
        '<path d="M16.4 8.8a6.2 6.2 0 0 1 0 6.4"/>'
        '<path d="M4.5 5.9a10.2 10.2 0 0 0 0 12.2"/>'
        '<path d="M19.5 5.9a10.2 10.2 0 0 1 0 12.2"/>'
    ),
    "lock": (
        '<rect x="4.8" y="10.6" width="14.4" height="9.4" rx="2"/>'
        '<path d="M8.2 10.6V7.9a3.8 3.8 0 0 1 7.6 0v2.7"/>'
    ),
    "custom": (
        '<circle cx="9.6" cy="7.8" r="3.3"/>'
        '<path d="M3.6 19.4c0-3.1 2.7-5.2 6-5.2 .7 0 1.4.1 2 .3"/>'
        '<circle cx="17.4" cy="17.4" r="2.7"/>'
        '<path d="M17.4 13.9v1M17.4 20.9v1M13.9 17.4h1M20.9 17.4h1"/>'
    ),
    "power": (
        '<path d="M12 3.2v8.4"/>'
        '<path d="M18.1 6.6a8.6 8.6 0 1 1-12.2 0"/>'
    ),
    "speaker": (
        '<path d="M11.2 4.6 6.4 8.8H3v6.4h3.4l4.8 4.2z"/>'
        '<path d="M15.4 9.2a4.4 4.4 0 0 1 0 5.6"/>'
        '<path d="M18.4 6.2a8.6 8.6 0 0 1 0 11.6"/>'
    ),
    "file": (
        '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/>'
        '<path d="M13.8 3.2V8h4.8"/>'
        '<circle cx="10.2" cy="16.2" r="1.7"/>'
        '<path d="M11.9 16.2v-4.4l3.1-.8"/>'
    ),
    "wave": (
        '<path d="M2.4 12h2.7l1.9-6.4L10 18.6l2.6-13.2 2.4 9.4 1.6-2.8h5"/>'
    ),
    "check": '<path d="M4.6 12.6 9.4 17.4 19.4 6.8"/>',
    "close": '<path d="M5.6 5.6 18.4 18.4M18.4 5.6 5.6 18.4"/>',
    "minimize": '<path d="M5 12.2h14"/>',
    "maximize": '<rect x="5.4" y="5.4" width="13.2" height="13.2" rx="1.8"/>',
    "restore": (
        '<rect x="7.6" y="7.6" width="11" height="11" rx="1.8"/>'
        '<path d="M5.4 14.6V6.6a2 2 0 0 1 2-2h8"/>'
    ),
    "reset": (
        '<path d="M20.2 12a8.2 8.2 0 1 1-2.6-6"/>'
        '<path d="M20.4 4.6v5.2h-5.2"/>'
    ),
    "export": (
        '<path d="M12 15.4V3.6"/><path d="M7.8 7.8 12 3.6l4.2 4.2"/>'
        '<path d="M4.4 14.6v4a2 2 0 0 0 2 2h11.2a2 2 0 0 0 2-2v-4"/>'
    ),
    "info": (
        '<circle cx="12" cy="12" r="8.8"/>'
        '<path d="M12 11.2v5"/><circle cx="12" cy="7.9" r="0.95"/>'
    ),
    "warn": (
        '<path d="M12 3.6 21.4 19.6H2.6z"/>'
        '<path d="M12 9.4v4.4"/><circle cx="12" cy="16.7" r="0.95"/>'
    ),
    "sliders": (
        '<path d="M6.4 20V14M6.4 10V4M12 20v-8M12 8V4M17.6 20v-4M17.6 12V4"/>'
        '<path d="M3.6 14h5.6M9.2 8h5.6M14.8 16h5.6"/>'
    ),
}

_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" '
    'fill="none" stroke="{color}" stroke-width="{width}" '
    'stroke-linecap="round" stroke-linejoin="round">{body}</svg>'
)

_cache: dict[tuple, QPixmap] = {}


def pixmap(name: str, size: int, color, width: float = 1.7, dpr: float = 1.0) -> QPixmap:
    body = _BODIES.get(name)
    if body is None:
        return QPixmap()

    hexcolor = color if isinstance(color, str) else color.name()
    alpha = 1.0 if isinstance(color, str) else color.alphaF()
    key = (name, size, hexcolor, round(alpha, 3), width, round(dpr, 2))
    cached = _cache.get(key)
    if cached is not None:
        return cached

    markup = _SVG.format(color=hexcolor, width=width, body=body)
    renderer = QSvgRenderer(QByteArray(markup.encode("utf-8")))

    pm = QPixmap(int(size * dpr), int(size * dpr))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.transparent)
    painter = QPainter(pm)
    painter.setRenderHint(QPainter.Antialiasing, True)
    if alpha < 1.0:
        painter.setOpacity(alpha)
    renderer.render(painter)
    painter.end()

    _cache[key] = pm
    return pm


def icon(name: str, size: int, color, width: float = 1.7) -> QIcon:
    return QIcon(pixmap(name, size, color, width))
