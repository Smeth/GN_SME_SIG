"""Saisie manuelle d'une période de congé (registre agent_conge)."""

from __future__ import annotations

from datetime import date

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QVBoxLayout,
)

from sme_gend.config.settings import Settings
from sme_gend.services.agent_conge_service import (
    CONGE_TYPE_ADMIN,
    CONGE_TYPES_SAISIE,
    CONGE_TYPE_LABELS,
    quota_days_between,
)
from sme_gend.models.agent_evenement import AgentCongeRow
from sme_gend.ui.widgets.date_input import FrenchDateEdit


def optional_date(widget: FrenchDateEdit, label: str) -> date | None:
    """Date facultative : vide → ``None`` ; saisie incomplète ou impossible → ``ValueError``."""
    if not widget.text_for_validation().strip():
        return None
    value = widget.to_datetime()
    if value is None:
        raise ValueError(f"Date de {label} invalide : saisissez jj/mm/aaaa ou laissez le champ vide.")
    return value.date()


class CongeEditDialog(QDialog):
    def __init__(
        self,
        parent,
        settings: Settings,
        legacy_agent_id: str,
        *,
        sme_periode_mois: str | None = None,
        conge: AgentCongeRow | None = None,
    ) -> None:
        super().__init__(parent)
        self._settings = settings
        self._legacy = str(legacy_agent_id or "").strip()
        self._mois = (sme_periode_mois or "").strip() or None
        self.setWindowTitle("Modifier un congé" if conge else "Ajouter un congé")
        self.setModal(True)
        self.setMinimumWidth(440)
        self.resize(460, 300)

        lay = QVBoxLayout(self)
        hint = QLabel(
            "Enregistrez un congé. Les dates sont facultatives : sans dates, le congé est "
            "rattaché au mois SME consulté. Elles se saisissent en jj/mm/aaaa (chiffres seuls) "
            "ou via le calendrier 📅 ; le nombre de jours est calculé quand les deux dates "
            "sont renseignées (début et fin inclus)."
        )
        hint.setWordWrap(True)
        lay.addWidget(hint)

        form = QFormLayout()
        self._type = QComboBox()
        # CongéAdmin = Congé : un seul type proposé. Une ancienne fiche d'un autre type
        # reste affichée telle quelle.
        for code in CONGE_TYPES_SAISIE:
            self._type.addItem(CONGE_TYPE_LABELS[code], code)
        if conge and conge.type_conge and self._type.findData(conge.type_conge) < 0:
            self._type.addItem(CONGE_TYPE_LABELS.get(conge.type_conge, conge.type_conge), conge.type_conge)
        self._debut = FrenchDateEdit(optional=True)
        self._fin = FrenchDateEdit(optional=True)
        if conge:
            if conge.date_debut:
                self._debut.set_from_text(conge.date_debut)
            if conge.date_fin:
                self._fin.set_from_text(conge.date_fin)
            idx = self._type.findData(conge.type_conge)
            if idx >= 0:
                self._type.setCurrentIndex(idx)
            self._obs = QLineEdit(conge.observation or "")
            self._lieu = QLineEdit(conge.lieu or "")
        else:
            self._obs = QLineEdit()
            self._lieu = QLineEdit()
        self._lieu.setPlaceholderText("Facultatif — ville, pays…")
        self._lieu.setMaxLength(256)
        self._jours = QLabel("1")
        self._jours.setObjectName("congeJoursValue")
        self._jours.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        # Champ « Type » retiré de l'écran (CongéAdmin = Congé, un seul type) ; la valeur
        # reste portée par self._type pour conserver le type d'une ancienne fiche.
        self._type.setVisible(False)
        if not self._mois:
            self._debut.setToolTip(
                "Obligatoire ici : aucun mois SME n'est disponible pour rattacher un congé sans date."
            )
        form.addRow("Date début :", self._debut)
        form.addRow("Date fin :", self._fin)
        form.addRow("Jours :", self._jours)
        form.addRow("Lieu :", self._lieu)
        form.addRow("Observation :", self._obs)
        lay.addLayout(form)

        self._debut.changed.connect(self._sync_jours)
        self._fin.changed.connect(self._sync_jours)
        self._sync_jours()

        bb = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        bb.accepted.connect(self._on_ok)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def _dates(self) -> tuple[date | None, date | None]:
        """Dates saisies (chacune facultative). ``ValueError`` si un champ rempli est invalide."""
        return optional_date(self._debut, "début"), optional_date(self._fin, "fin")

    def _sync_jours(self) -> None:
        try:
            d0, d1 = self._dates()
        except ValueError:
            d0 = d1 = None
        if d0 is None or d1 is None:
            self._jours.setText("—")
            self._jours.setStyleSheet("")
            self._jours.setToolTip("Calculé quand les deux dates sont renseignées.")
            return
        quota = quota_days_between(d0, d1)
        if quota is None:
            self._jours.setText("—")
            self._jours.setStyleSheet("color: #c62828;")
            self._jours.setToolTip("La date de fin doit être ≥ à la date de début.")
            return
        self._jours.setStyleSheet("")
        self._jours.setToolTip("Nombre de jours calendaires (début et fin inclus).")
        n = int(quota) if quota == int(quota) else quota
        label = f"{n} jour" if n == 1 else f"{n} jours"
        self._jours.setText(label)

    def _on_ok(self) -> None:
        if not self._legacy:
            QMessageBox.warning(self, "Congé", "Identifiant agent manquant.")
            return
        try:
            d0, d1 = self._dates()
        except ValueError as exc:
            QMessageBox.warning(self, "Congé", str(exc))
            return
        if d0 is not None and d1 is not None and d1 < d0:
            QMessageBox.warning(self, "Congé", "La date de fin doit être ≥ à la date de début.")
            return
        if d0 is None and not self._mois:
            QMessageBox.warning(self, "Congé", "Sans date de début, aucun mois SME n'est disponible "
                                "pour rattacher le congé. Renseignez la date de début.")
            return
        self.accept()

    def values(self) -> dict:
        d0, d1 = self._dates()
        return {
            "type_code": str(self._type.currentData()),
            "date_debut": d0,
            "date_fin": d1,
            "quota_jours": quota_days_between(d0, d1),
            "lieu": self._lieu.text().strip() or None,
            "observation": self._obs.text().strip() or None,
            "sme_mois": self._mois,
        }
