"""Attribution d'un ordre, d'une décoration ou d'une médaille à un agent."""

from __future__ import annotations

from datetime import date

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QTextEdit,
    QVBoxLayout,
)

from sme_gend.ui.widgets.required_note import required_fields_note
from sme_gend.models.distinction_ref import (
    DISTINCTION_KIND_DECORATION,
    DISTINCTION_KIND_MEDAILLE,
    AgentDistinctionRow,
    DistinctionRefRow,
)
from sme_gend.services.distinction_nomenclature import distinction_type_label, grade_suggestions
from sme_gend.ui.widgets.date_input import FrenchDateEdit


class AgentDistinctionEditDialog(QDialog):
    def __init__(
        self,
        parent,
        *,
        medailles: list[DistinctionRefRow],
        decorations: list[DistinctionRefRow],
        existing: AgentDistinctionRow | None = None,
        agent_label: str | None = None,
    ) -> None:
        super().__init__(parent)
        title = "Modifier la distinction" if existing else "Attribuer une distinction"
        self.setWindowTitle(f"{title} — {agent_label}" if agent_label else title)
        self.setMinimumWidth(500)
        self._result: dict | None = None
        # Une seule liste, ordres et décorations d'abord (préséance), puis médailles.
        self._choices: list[tuple[str, DistinctionRefRow]] = (
            [(DISTINCTION_KIND_DECORATION, r) for r in decorations]
            + [(DISTINCTION_KIND_MEDAILLE, r) for r in medailles]
        )

        self._ref = QComboBox()
        for index, (kind, ref) in enumerate(self._choices):
            self._ref.addItem(f"{ref.display_label()}  ({distinction_type_label(kind, ref.categorie)})", index)
        if not self._choices:
            self._ref.addItem("(nomenclature vide — Administration → Médailles & décorations)", None)
        self._grade = QComboBox()
        self._grade.setEditable(True)
        self._grade.lineEdit().setPlaceholderText("Chevalier, Officier… ou Or, Argent, Bronze (facultatif)")
        self._date_attr = FrenchDateEdit()
        self._date_jo = FrenchDateEdit()
        self._num_arrete = QLineEdit()
        self._num_arrete.setPlaceholderText("N° du décret ou de l'arrêté")
        self._date_arrete = FrenchDateEdit()
        self._citation = QTextEdit()
        self._citation.setMaximumHeight(80)
        self._ref.currentIndexChanged.connect(self._refresh_grades)

        if existing:
            ref_id = existing.ref_medaille_id or existing.ref_decoration_id
            for index, (kind, ref) in enumerate(self._choices):
                if kind == existing.kind and ref.id == ref_id:
                    self._ref.setCurrentIndex(index)
                    break
            if existing.date_attribution:
                self._date_attr.set_from_text(existing.date_attribution.isoformat())
            if existing.date_publication_journal:
                self._date_jo.set_from_text(existing.date_publication_journal.isoformat())
            self._num_arrete.setText(existing.numero_arrete or "")
            if existing.date_arrete:
                self._date_arrete.set_from_text(existing.date_arrete.isoformat())
            self._citation.setPlainText(existing.citation or "")
        self._refresh_grades()
        if existing and existing.grade_distinction:
            self._grade.setCurrentText(existing.grade_distinction)

        form = QFormLayout()
        form.addRow("Distinction *", self._ref)
        form.addRow("Grade / classe", self._grade)
        form.addRow("Date d'attribution", self._date_attr)
        form.addRow("N° décret / arrêté", self._num_arrete)
        form.addRow("Date du décret / arrêté", self._date_arrete)
        form.addRow("Publication au JO", self._date_jo)
        form.addRow("Citation / motif", self._citation)
        note = QLabel("La liste des grades n'est qu'une aide : saisissez le grade tel qu'il figure au décret.")
        note.setWordWrap(True)
        note.setObjectName("mutedHint")

        bb = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        bb.accepted.connect(self._on_ok)
        bb.rejected.connect(self.reject)

        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(required_fields_note())
        lay.addWidget(note)
        lay.addWidget(bb)

    def _current(self) -> tuple[str, DistinctionRefRow] | None:
        index = self._ref.currentData()
        return self._choices[index] if index is not None and 0 <= index < len(self._choices) else None

    def _refresh_grades(self, *_args) -> None:
        typed = self._grade.currentText()
        self._grade.clear()
        current = self._current()
        if current is not None:
            self._grade.addItems(["", *grade_suggestions(current[0], current[1].categorie)])
        self._grade.setCurrentText(typed)

    def _on_ok(self) -> None:
        current = self._current()
        if current is None:
            QMessageBox.warning(self, "Distinction", "Choisissez une distinction dans la nomenclature.")
            return
        kind, ref = current

        def _opt_date(widget: FrenchDateEdit) -> date | None:
            dt = widget.to_datetime()
            return dt.date() if dt else None

        self._result = {
            "kind": kind,
            "ref_medaille_id": int(ref.id) if kind == DISTINCTION_KIND_MEDAILLE else None,
            "ref_decoration_id": int(ref.id) if kind == DISTINCTION_KIND_DECORATION else None,
            "grade_distinction": self._grade.currentText().strip() or None,
            "date_attribution": _opt_date(self._date_attr),
            "date_publication_journal": _opt_date(self._date_jo),
            "numero_arrete": self._num_arrete.text().strip() or None,
            "date_arrete": _opt_date(self._date_arrete),
            "citation": self._citation.toPlainText().strip() or None,
        }
        self.accept()

    def values(self) -> dict:
        if self._result is None:
            raise RuntimeError("Dialog not accepted")
        return dict(self._result)
