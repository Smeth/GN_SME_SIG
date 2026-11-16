"""Images de remplacement de la fiche dossier : initiales de l'agent, code du grade."""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPixmap

from PySide6.QtWidgets import QApplication


def _dark() -> bool:
    """Thème déjà appliqué, sans relire la configuration (aucun accès base depuis l'affichage)."""
    app = QApplication.instance()
    return app is not None and app.property("sme_theme_effective") == "dark"


def _colors() -> tuple[str, str, str]:
    """(fond, texte, contour) lisibles en clair comme en sombre."""
    if _dark():
        return "#2a2c45", "#c5cae9", "#3f4266"
    return "#e8eaf6", "#3949ab", "#c5cae9"


def initials(name: str) -> str:
    words = [w for w in (name or "").replace("-", " ").split() if w[:1].isalpha()]
    if not words:
        return "?"
    if len(words) == 1:
        return words[0][:2].upper()
    return (words[0][0] + words[1][0]).upper()


def initials_placeholder(name: str, size: int = 150) -> QPixmap:
    """Photo absente : disque avec les initiales (« AG » pour AKOUANGUE Gervais)."""
    background, text, border = _colors()
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(QColor(border))
    p.setBrush(QColor(background))
    p.drawEllipse(QRectF(2, 2, size - 4, size - 4))
    font = QFont()
    font.setPixelSize(int(size * 0.36))
    font.setWeight(QFont.Weight.DemiBold)
    p.setFont(font)
    p.setPen(QColor(text))
    p.drawText(QRectF(0, 0, size, size), Qt.AlignmentFlag.AlignCenter, initials(name))
    p.end()
    return pm


def grade_placeholder(grade: str, width: int = 120) -> QPixmap:
    """Insigne absent : cadre neutre avec le grade, sans icône d'information."""
    background, text, border = _colors()
    height = int(width * 0.6)
    pm = QPixmap(width, height)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = p.pen()
    pen.setColor(QColor(border))
    pen.setStyle(Qt.PenStyle.DashLine)
    p.setPen(pen)
    p.setBrush(QColor(background))
    p.drawRoundedRect(QRectF(1, 1, width - 2, height - 2), 10, 10)
    font = QFont()
    font.setPixelSize(max(10, int(width * 0.095)))
    p.setFont(font)
    p.setPen(QColor(text))
    label = (grade or "").strip() or "Grade inconnu"
    p.drawText(QRectF(8, 6, width - 16, height * 0.62), Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, label)
    font.setPixelSize(max(9, int(width * 0.08)))
    p.setFont(font)
    p.setPen(QColor(border if _dark() else "#7986cb"))
    p.drawText(QRectF(4, height * 0.62, width - 8, height * 0.34), Qt.AlignmentFlag.AlignCenter, "Aucun insigne")
    p.end()
    return pm
