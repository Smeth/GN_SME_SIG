"""Icônes de la barre latérale : tracés simples, une icône distincte par page et par groupe.

Dessinées en SVG (trait arrondi, grille 24×24) et colorées au rendu, pour rester lisibles sur le
bleu nuit de la barre, en clair comme en sombre. Aucune icône système (rendu variable selon Windows).
"""
from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

ICON_LIGHT = "#e8eaf6"   # trait normal sur le bleu de la barre
ICON_DARK = "#101b63"    # trait sur fond jaune (élément sélectionné / groupe actif)
ACTIVE_BG = "#ffdc4a"

_SIZES = (16, 20, 22, 26, 32, 40, 44, 52, 64)

# Corps SVG (viewBox 0 0 24 24, trait seul).
_GLYPHS: dict[str, str] = {
    # --- pages ---
    "home": '<path d="M3 11l9-7 9 7"/><path d="M5 10v10h14V10"/><path d="M10 20v-6h4v6"/>',
    "list": '<path d="M9 6h11M9 12h11M9 18h11"/><circle cx="4.5" cy="6" r="1"/>'
            '<circle cx="4.5" cy="12" r="1"/><circle cx="4.5" cy="18" r="1"/>',
    "building": '<rect x="4" y="3" width="16" height="18" rx="1"/><path d="M8 7h2M14 7h2M8 11h2M14 11h2'
                'M8 15h2M14 15h2"/><path d="M10 21v-3h4v3"/>',
    "layout": '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 9h18M9 9v11"/>',
    "checklist": '<path d="M3 6l2 2 3-3M3 13l2 2 3-3"/><path d="M11 7h10M11 14h10M5 20h16"/>',
    "plane": '<path d="M21 4L3 11l7 2 2 7 9-16z"/><path d="M10 13l5-5"/>',
    "sitemap": '<rect x="9" y="3" width="6" height="5" rx="1"/><rect x="3" y="16" width="6" height="5" rx="1"/>'
               '<rect x="15" y="16" width="6" height="5" rx="1"/><path d="M12 8v4M6 16v-4h12v4"/>',
    "stripes": '<path d="M6 11l6-5 6 5"/><path d="M6 17l6-5 6 5"/>',
    "briefcase": '<rect x="3" y="7" width="18" height="13" rx="2"/><path d="M9 7V5a1 1 0 011-1h4a1 1 0 011 1v2'
                 '"/><path d="M3 13h18"/>',
    "sheet": '<rect x="4" y="3" width="16" height="18" rx="2"/><path d="M4 9h16M4 15h16M10 3v18"/>',
    "bars": '<path d="M4 20h16"/><rect x="5" y="11" width="3" height="7"/><rect x="10.5" y="6" width="3" '
            'height="12"/><rect x="16" y="13" width="3" height="5"/>',
    "archive": '<rect x="3" y="4" width="18" height="5" rx="1"/><path d="M5 9v10a1 1 0 001 1h12a1 1 0 001-1V9'
               '"/><path d="M10 13h4"/>',
    "sliders": '<path d="M4 6h9M17 6h3M4 12h3M11 12h9M4 18h11M19 18h1"/><circle cx="15" cy="6" r="2"/>'
               '<circle cx="9" cy="12" r="2"/><circle cx="17" cy="18" r="2"/>',
    "database": '<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v14c0 1.7 3.6 3 8 3s8-1.3 8-3V5"/>'
                '<path d="M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3"/>',
    "updown": '<path d="M7 20V4M3 8l4-4 4 4"/><path d="M17 4v16M13 16l4 4 4-4"/>',
    "medical": '<rect x="3" y="3" width="18" height="18" rx="3"/><path d="M12 8v8M8 12h8"/>',
    "hourglass": '<path d="M6 3h12M6 21h12"/><path d="M7 3c0 5 10 5 10 9s-10 4-10 9"/>'
                 '<path d="M17 3c0 5-10 5-10 9s10 4 10 9"/>',
    "stamp": '<path d="M9 13V9a3 3 0 116 0v4"/><path d="M4 13h16v4H4z"/><path d="M6 21h12"/>',
    "upload": '<path d="M12 15V3M7 8l5-5 5 5"/><path d="M4 15v4a2 2 0 002 2h12a2 2 0 002-2v-4"/>',
    "doc_clock": '<path d="M13 3H6a2 2 0 00-2 2v14a2 2 0 002 2h5"/><path d="M13 3l5 5h-5z"/>'
                 '<circle cx="17" cy="17" r="4"/><path d="M17 15v2l1.5 1"/>',
    "edit": '<path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 013 3L7 19l-4 1 1-4z"/>',
    "tag": '<path d="M3 12V4a1 1 0 011-1h8l9 9-9 9z"/><circle cx="8" cy="8" r="1.5"/>',
    "users": '<circle cx="9" cy="8" r="4"/><path d="M2 21v-1a6 6 0 0112 0v1"/><path d="M16 4a4 4 0 010 8"/>'
             '<path d="M18 15a5 5 0 014 5v1"/>',
    "calendar": '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/>',
    "shield": '<path d="M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z"/><path d="M12 9v4M12 16h.01"/>',
    "doc": '<path d="M14 3H6a2 2 0 00-2 2v14a2 2 0 002 2h12a2 2 0 002-2V9z"/><path d="M14 3v6h6"/>'
           '<path d="M8 13h8M8 17h8"/>',
    "cap": '<path d="M2 9l10-5 10 5-10 5z"/><path d="M6 11v5c0 1.5 3 3 6 3s6-1.5 6-3v-5"/><path d="M22 9v6"/>',
    "pin": '<path d="M12 21s-7-6.5-7-12a7 7 0 0114 0c0 5.5-7 12-7 12z"/><circle cx="12" cy="9" r="2.5"/>',
    "user_x": '<circle cx="9" cy="8" r="4"/><path d="M2 21v-1a6 6 0 0112 0v1"/><path d="M17 8l4 4M21 8l-4 4"/>',
    "sun": '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M2 12h2M20 12h2M4.9 4.9l1.4 1.4'
           'M17.7 17.7l1.4 1.4M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
    "medal": '<circle cx="12" cy="15" r="6"/><path d="M8 3l2 6M16 3l-2 6M7 3h10"/><path d="M12 12v6"/>',
    "trend": '<path d="M3 17l6-6 4 4 8-8"/><path d="M15 7h6v6"/>',
    "trash": '<path d="M3 6h18"/><path d="M8 6V4a1 1 0 011-1h6a1 1 0 011 1v2"/>'
             '<path d="M5 6l1 14a1 1 0 001 1h10a1 1 0 001-1l1-14"/><path d="M10 11v6M14 11v6"/>',
    "bell": '<path d="M6 16V11a6 6 0 0112 0v5l2 2H4z"/><path d="M10 21h4"/>',
    "pulse": '<path d="M3 12h4l3-7 4 14 3-7h4"/>',
    "signpost": '<path d="M12 3v18M8 21h8"/><path d="M5 6h12l3 2.5-3 2.5H5z"/>',
    # --- groupes ---
    "user_search": '<circle cx="9" cy="8" r="4"/><path d="M2 21v-1a6 6 0 019-5.2"/><circle cx="17" cy="16" r="3"'
                   '/><path d="M19.2 18.2L22 21"/>',
    "layers": '<path d="M12 3l9 5-9 5-9-5z"/><path d="M3 13l9 5 9-5"/>',
    "clipboard": '<rect x="5" y="4" width="14" height="17" rx="2"/><path d="M9 4V3h6v1"/><path d="M9 10h6'
                 'M9 14h6M9 18h3"/>',
    "calendar_check": '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/>'
                      '<path d="M9 15l2 2 4-4"/>',
    "star": '<path d="M12 3l2.8 5.7 6.2.9-4.5 4.4 1 6.2L12 17.3 6.5 20.2l1-6.2L3 9.6l6.2-.9z"/>',
    "certificate": '<path d="M14 3H6a2 2 0 00-2 2v14a2 2 0 002 2h6"/><path d="M14 3l5 5v2"/><path d="M8 9h4'
                   'M8 13h3"/><circle cx="17" cy="15" r="3"/><path d="M15.5 17.5L15 22l2-1 2 1-.5-4.5"/>',
    "gear": '<circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9l2.1 2.1'
            'M17 17l2.1 2.1M4.9 19.1L7 17M17 7l2.1-2.1"/><circle cx="12" cy="12" r="7"/>',
    # --- commandes de la barre ---
    "chevrons_right": '<path d="M6 6l6 6-6 6M13 6l6 6-6 6"/>',
    "chevrons_left": '<path d="M18 6l-6 6 6 6M11 6l-6 6 6 6"/>',
    "lock": '<rect x="4" y="11" width="16" height="10" rx="2"/><path d="M8 11V7a4 4 0 018 0v4"/>'
            '<path d="M12 15v2"/>',
    "search": '<circle cx="11" cy="11" r="7"/><path d="M16 16l5 5"/>',
    "logout": '<path d="M10 4H5a1 1 0 00-1 1v14a1 1 0 001 1h5"/><path d="M15 8l4 4-4 4M19 12H9"/>',
}


def _svg(key: str, color: str) -> bytes:
    body = _GLYPHS[key]
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
        f'stroke="{color}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">'
        f"{body}</svg>"
    ).encode("utf-8")


def _render(key: str, color: str, size: int, *, background: str | None = None,
            opacity: float = 1.0) -> QPixmap:
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pm)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setOpacity(opacity)
    inset = 0.0
    if background:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(background))
        painter.drawRoundedRect(QRectF(0, 0, size, size), size * 0.24, size * 0.24)
        inset = size * 0.17
    QSvgRenderer(QByteArray(_svg(key, color))).render(
        painter, QRectF(inset, inset, size - 2 * inset, size - 2 * inset))
    painter.end()
    return pm


@lru_cache(maxsize=None)
def menu_icon(key: str, *, dark_background: bool) -> QIcon:
    """Même dessin pour un menu flottant : trait foncé sur fond clair, clair sur fond sombre."""
    color = ICON_LIGHT if dark_background else ICON_DARK
    icon = QIcon()
    for size in _SIZES:
        icon.addPixmap(_render(key, color, size), QIcon.Mode.Normal)
        icon.addPixmap(_render(key, color, size, opacity=0.4), QIcon.Mode.Disabled)
    return icon


@lru_cache(maxsize=None)
def sidebar_icon(key: str, *, active: bool = False) -> QIcon:
    """Icône claire ; foncée quand l'élément est sélectionné. ``active`` : pastille jaune (groupe ouvert)."""
    icon = QIcon()
    for size in _SIZES:
        if active:
            pm = _render(key, ICON_DARK, size, background=ACTIVE_BG)
            icon.addPixmap(pm, QIcon.Mode.Normal)
            icon.addPixmap(pm, QIcon.Mode.Selected)
            icon.addPixmap(pm, QIcon.Mode.Active)
        else:
            icon.addPixmap(_render(key, ICON_LIGHT, size), QIcon.Mode.Normal)
            icon.addPixmap(_render(key, ICON_LIGHT, size), QIcon.Mode.Active)
            icon.addPixmap(_render(key, ICON_DARK, size), QIcon.Mode.Selected)
            icon.addPixmap(_render(key, ICON_LIGHT, size, opacity=0.35), QIcon.Mode.Disabled)
    return icon


def glyph_keys() -> frozenset[str]:
    return frozenset(_GLYPHS)
