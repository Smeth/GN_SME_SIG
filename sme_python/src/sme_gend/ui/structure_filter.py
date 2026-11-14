"""Filtre « Toutes les structures » des sous-modules de suivi administratif.

Même comportement que Missions, Désertions, Mise en route et Congés : la liste
propose les structures présentes dans les lignes affichables et garde le choix
de l'utilisateur tant que cette structure existe encore.
"""
from __future__ import annotations

from typing import Callable, Iterable

from PySide6.QtWidgets import QComboBox

ALL_STRUCTURES = "Toutes les structures"


def make_structure_filter(on_change: Callable[..., None]) -> QComboBox:
    combo = QComboBox()
    combo.setMinimumWidth(180)
    combo.setToolTip("Filtrer par structure")
    combo.addItem(ALL_STRUCTURES, None)
    combo.currentIndexChanged.connect(on_change)
    return combo


def refresh_structure_filter(combo: QComboBox, structures: Iterable[str | None]) -> str | None:
    """Recharge les choix (sans déclencher le filtre) et retourne la structure retenue."""
    selected = combo.currentData()
    values = sorted({(s or "").strip() for s in structures if (s or "").strip()}, key=str.casefold)
    combo.blockSignals(True)
    combo.clear()
    combo.addItem(ALL_STRUCTURES, None)
    for value in values:
        combo.addItem(value, value)
    combo.setCurrentIndex(max(0, combo.findData(selected)))
    combo.blockSignals(False)
    return combo.currentData()


def structure_matches(value: str | None, selected: str | None) -> bool:
    return selected is None or (value or "").strip() == selected
