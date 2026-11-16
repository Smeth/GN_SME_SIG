"""Contrôle des écarts entre le mois ouvert et l'historique daté (option C).

Dans un mois ouvert, la ligne saisie fait foi : le recalcul ne corrige pas en
silence. Cette fenêtre montre où la ligne du mois diffère de ce que donne
l'historique (position, grade, affectation, diplôme) et laisse l'utilisateur
aligner les lignes qu'il choisit. Rien n'est modifié sans son choix.
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QHeaderView, QLabel, QMessageBox, QPushButton,
    QTableWidget, QTableWidgetItem, QVBoxLayout,
)


def _text(value) -> str:
    if value is None or value == "":
        return "—"
    if hasattr(value, "strftime"):
        return value.strftime("%d/%m/%Y")
    return str(value)


class HistoryGapDialog(QDialog):
    HEADERS = ("✓", "Agent", "Champ", "Valeur du mois", "Selon l'historique")

    def __init__(self, parent, *, month: str, gaps: list[dict], names: dict[str, str], can_edit: bool):
        super().__init__(parent)
        self.setWindowTitle(f"Écarts historique / mois — {month}")
        self.resize(820, 520)
        self._gaps = gaps
        intro = QLabel(
            f"<b>{len(gaps)} écart(s)</b> entre les lignes de {month} et l'historique daté. "
            "La ligne du mois fait foi : rien n'est corrigé sans votre choix. "
            "Cochez les écarts à aligner sur l'historique (toute la composante de la ligne "
            "est alignée : par exemple structure, fonction et subdivision ensemble).")
        intro.setWordWrap(True)
        self._table = QTableWidget(len(gaps), len(self.HEADERS))
        self._table.setHorizontalHeaderLabels(list(self.HEADERS))
        self._table.verticalHeader().setVisible(False)
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        for i, gap in enumerate(gaps):
            check = QTableWidgetItem("")
            check.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable)
            check.setCheckState(Qt.CheckState.Unchecked)
            self._table.setItem(i, 0, check)
            name = names.get(str(gap["carriere_id"])) or gap.get("legacy_id") or str(gap["carriere_id"])
            for col, value in enumerate((name, gap["label"], _text(gap["current"]), _text(gap["expected"])), 1):
                self._table.setItem(i, col, QTableWidgetItem(value))
        header = self._table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        self._btn_align = QPushButton("Aligner les écarts cochés sur l'historique")
        self._btn_align.setEnabled(can_edit and bool(gaps))
        self._btn_align.clicked.connect(self._on_align)
        buttons.addButton(self._btn_align, QDialogButtonBox.ButtonRole.ActionRole)
        lay = QVBoxLayout(self)
        lay.addWidget(intro)
        lay.addWidget(self._table, 1)
        lay.addWidget(buttons)
        self._selected: list[dict] = []

    def checked_gaps(self) -> list[dict]:
        return [gap for i, gap in enumerate(self._gaps)
                if self._table.item(i, 0).checkState() == Qt.CheckState.Checked]

    def _on_align(self) -> None:
        self._selected = self.checked_gaps()
        if not self._selected:
            QMessageBox.information(self, "Écarts", "Cochez au moins un écart.")
            return
        self.accept()

    def selected(self) -> list[dict]:
        return self._selected
