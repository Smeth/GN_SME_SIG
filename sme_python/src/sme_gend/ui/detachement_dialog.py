"""Fiche détachement — mêmes champs que la table Access ``TabDetachement``.

| Champ de la fiche              | Access TabDetachement |
|--------------------------------|-----------------------|
| Date du détachement *          | DateDet               |
| Organisme d'accueil (sigle) *  | Autorite              |
| Lieu (ville)                   | Lieu                  |
| Référence de la note / décision| RefNds                |

Aucun autre champ : la fiche reste identique partout (Edition SME, fiche agent,
détachement groupé, modification depuis le dossier).
"""
from __future__ import annotations

from datetime import date, datetime

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCompleter, QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit,
    QMessageBox, QVBoxLayout,
)

from sme_gend.ui.widgets.required_note import required_fields_note
from sme_gend.services.detachement import DetachementFiche
from sme_gend.ui.widgets.date_input import FrenchDateEdit


class DetachementDialog(QDialog):
    def __init__(self, parent=None, *, agent_label: str, existing: DetachementFiche | None = None,
                 default_date: date | None = None, sigles: list[str] | None = None,
                 intro: str | None = None):
        super().__init__(parent)
        self.setWindowTitle(f"Détachement — {agent_label}")
        self.setMinimumWidth(460)
        self._value: DetachementFiche | None = None
        self._date = FrenchDateEdit(optional=False)
        self._autorite = QLineEdit()
        self._lieu = QLineEdit()
        self._reference = QLineEdit()
        for edit in (self._autorite, self._lieu, self._reference):
            edit.setMaxLength(255)
        # Libellés = noms des colonnes Access TabDetachement ; l'aide reste en placeholder.
        self._date.setToolTip("Date du détachement")
        self._autorite.setPlaceholderText("Sigle de l'organisme d'accueil (ex. EMP-PR, DGFE)")
        self._lieu.setPlaceholderText("Ville (ex. Brazzaville)")
        self._reference.setPlaceholderText("Référence de la note de service / décision")
        if sigles:
            completer = QCompleter(sorted(set(sigles), key=str.casefold), self)
            completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
            self._autorite.setCompleter(completer)
        start = existing.date_detachement if existing else default_date
        if isinstance(start, datetime):
            start = start.date()
        if start:
            self._date.set_from_text(start.strftime("%d/%m/%Y"))
        if existing:
            self._autorite.setText(existing.autorite or "")
            self._lieu.setText(existing.lieu or "")
            self._reference.setText(existing.reference or "")
        form = QFormLayout()
        form.addRow("DateDet *", self._date)
        form.addRow("Autorite *", self._autorite)
        form.addRow("Lieu", self._lieu)
        form.addRow("RefNds", self._reference)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._validate)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        if intro:
            label = QLabel(intro)
            label.setWordWrap(True)
            layout.addWidget(label)
        layout.addLayout(form)
        layout.addWidget(required_fields_note())
        layout.addWidget(buttons)

    def _read(self) -> DetachementFiche | None:
        day = self._date.to_datetime()
        autorite = self._autorite.text().strip()
        if day is None or not autorite:
            return None
        return DetachementFiche(
            date_detachement=day.date(),
            autorite=autorite,
            lieu=self._lieu.text().strip() or None,
            reference=self._reference.text().strip() or None,
        )

    def _validate(self) -> None:
        value = self._read()
        if value is None:
            QMessageBox.warning(self, "Détachement",
                                "Renseignez DateDet (date du détachement) et Autorite (organisme d'accueil).")
            return
        self._value = value
        self.accept()

    def value(self) -> DetachementFiche | None:
        return self._value

    @classmethod
    def run(cls, parent, **kwargs) -> DetachementFiche | None:
        dialog = cls(parent, **kwargs)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return None
        return dialog.value()
