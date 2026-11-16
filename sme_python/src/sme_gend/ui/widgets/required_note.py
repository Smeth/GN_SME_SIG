"""Note commune des formulaires : les libellés suivis de « * » sont obligatoires."""

from __future__ import annotations

from PySide6.QtWidgets import QLabel, QWidget

REQUIRED_NOTE_TEXT = "* : champ obligatoire"


def required_fields_note(parent: QWidget | None = None) -> QLabel:
    """Petit libellé discret à placer sous un formulaire contenant des champs « * »."""
    label = QLabel(REQUIRED_NOTE_TEXT, parent)
    label.setObjectName("mutedHint")
    return label
