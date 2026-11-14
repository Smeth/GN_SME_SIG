"""Bloc lecture seule « Situation en cours » (fiche personnel, dossier)."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QGridLayout, QLabel, QVBoxLayout, QWidget

from sme_gend.config.settings import Settings
from sme_gend.models.liste_generale import ListeGeneraleRow
from sme_gend.services.personnel_situation_context import (
    build_situation_en_cours,
    section_title,
)


def situation_en_cours_card(
    row: ListeGeneraleRow,
    settings: Settings | None,
    parent: QWidget | None = None,
) -> QFrame | None:
    """Carte de synthèse lecture seule, ou ``None`` sans situation particulière."""
    if settings is None:
        return None
    situation = build_situation_en_cours(row, settings)
    if situation is None:
        return None

    card = QFrame(parent)
    card.setObjectName("DossierSectionCard")
    layout = QVBoxLayout(card)
    layout.setSpacing(10)
    layout.setContentsMargins(16, 14, 16, 16)

    title = QLabel(section_title())
    title.setObjectName("DossierSectionTitle")
    layout.addWidget(title)

    separator = QFrame()
    separator.setObjectName("DossierSectionSep")
    separator.setFrameShape(QFrame.Shape.HLine)
    layout.addWidget(separator)

    grid = QGridLayout()
    grid.setVerticalSpacing(4)
    grid.setHorizontalSpacing(24)
    columns = 3
    for index, (label, value) in enumerate(situation.fields):
        row_index, column = divmod(index, columns)
        lbl = QLabel(label)
        lbl.setObjectName("DossierFieldLabel")
        val = QLabel(value or "—")
        val.setWordWrap(True)
        val.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        val.setObjectName("DossierFieldValue")
        grid.addWidget(lbl, row_index * 2, column)
        grid.addWidget(val, row_index * 2 + 1, column)
    for column in range(columns):
        grid.setColumnStretch(column, 1)
    layout.addLayout(grid)

    return card
