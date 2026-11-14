"""Fiches du mois portées par la carrière : punition / détention et instance de mise en route.

Mêmes champs que les modules « Malades & punis » et « Instance de mise en route » :
une seule fiche, quel que soit l'écran depuis lequel la position est changée.
"""

from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit, QMessageBox, QTextEdit, QVBoxLayout,
)

from sme_gend.models.numerique_satellite import MiseRouteDetail, PunitionDetail
from sme_gend.ui.widgets.date_input import FrenchDateEdit


def _multiline(text: str | None, placeholder: str) -> QTextEdit:
    edit = QTextEdit()
    edit.setAcceptRichText(False)
    edit.setPlaceholderText(placeholder)
    edit.setMaximumHeight(110)
    edit.setPlainText(text or "")
    return edit


class PunitionFicheDialog(QDialog):
    """Fiche punition / détention (lieu de détention, motif, peine) — tous facultatifs."""

    def __init__(self, parent, *, agent_label: str, existing: PunitionDetail | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Punis — {agent_label}")
        self.setMinimumWidth(460)
        existing = existing or PunitionDetail()
        self._lieu = QLineEdit(existing.lieu_detention or "")
        self._lieu.setMaxLength(256)
        self._lieu.setPlaceholderText("Ex. : Prison militaire, salle d'arrêt…")
        self._motif = _multiline(existing.motif, "Motif de la punition ou de la mesure disciplinaire…")
        self._peine = QLineEdit(existing.peine or "")
        self._peine.setMaxLength(256)
        self._peine.setPlaceholderText("Ex. : 30 jours d'arrêt")
        form = QFormLayout()
        form.addRow("Lieu de détention :", self._lieu)
        form.addRow("Motif :", self._motif)
        form.addRow("Peine :", self._peine)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        hint = QLabel("Fiche du mois, identique à celle du module « Malades & punis ». Champs facultatifs.")
        hint.setWordWrap(True)
        lay.addWidget(hint)
        lay.addLayout(form)
        lay.addWidget(buttons)

    def value(self) -> PunitionDetail:
        return PunitionDetail(self._lieu.text().strip() or None,
                              self._motif.toPlainText().strip() or None,
                              self._peine.text().strip() or None)


class MiseRouteFicheDialog(QDialog):
    """Fiche instance de mise en route (destination, date, référence, observation) — facultatifs."""

    def __init__(self, parent, *, agent_label: str, existing: MiseRouteDetail | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Instance de mise en route — {agent_label}")
        self.setMinimumWidth(460)
        existing = existing or MiseRouteDetail()
        self._destination = QLineEdit(existing.destination or "")
        self._destination.setMaxLength(256)
        self._destination.setPlaceholderText("Unité / lieu de destination")
        self._date = FrenchDateEdit(optional=True)
        if existing.date_mise_route:
            self._date.set_from_text(existing.date_mise_route.strftime("%d/%m/%Y"))
        self._reference = QLineEdit(existing.reference or "")
        self._reference.setMaxLength(256)
        self._reference.setPlaceholderText("Décision, note de service…")
        self._observation = _multiline(existing.observation, "Observation")
        form = QFormLayout()
        form.addRow("Destination :", self._destination)
        form.addRow("Date de mise en route :", self._date)
        form.addRow("Référence :", self._reference)
        form.addRow("Observation :", self._observation)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._validate)
        buttons.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        hint = QLabel("Fiche du mois, identique à celle du module « Instance de mise en route ». "
                      "Champs facultatifs.")
        hint.setWordWrap(True)
        lay.addWidget(hint)
        lay.addLayout(form)
        lay.addWidget(buttons)

    def _validate(self) -> None:
        from sme_gend.ui.conge_edit_dialog import optional_date
        try:
            optional_date(self._date, "mise en route")
        except ValueError as exc:
            QMessageBox.warning(self, "Instance de mise en route", str(exc))
            return
        self.accept()

    def value(self) -> MiseRouteDetail:
        from sme_gend.ui.conge_edit_dialog import optional_date
        return MiseRouteDetail(self._destination.text().strip() or None,
                               optional_date(self._date, "mise en route"),
                               self._reference.text().strip() or None,
                               self._observation.toPlainText().strip() or None)
