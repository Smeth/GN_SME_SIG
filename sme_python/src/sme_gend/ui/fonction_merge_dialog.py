"""Fusionner des doublons de fonction (ex. CHEF_SEC → CHEF SEC), sans toucher aux mois clôturés."""

from __future__ import annotations

import re
import unicodedata

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QVBoxLayout,
    QWidget,
)

from sme_gend.ui.widgets.required_note import required_fields_note
from sme_gend.models.fonction_ref import FonctionRefRow
from sme_gend.services.search_text import normalize_search_text


def variant_key(libelle: str) -> str:
    """Clé qui rapproche les variantes d'écriture : accents, casse, _ - / et espaces ignorés."""
    text = unicodedata.normalize("NFKD", libelle or "").encode("ascii", "ignore").decode().upper()
    return re.sub(r"[^A-Z0-9]+", "", text)


def merge_plan_text(target: FonctionRefRow, sources: list[FonctionRefRow], impact) -> str:
    career, assignments, frozen = (tuple(impact) + (0, 0, 0))[:3]
    lines = [
        f"Garder « {target.libelle} » et y fusionner :",
        *[f"   • {src.libelle}" for src in sources],
        "",
        f"{career} situation(s) de carrière des mois ouverts et {assignments} affectation(s) "
        f"prendront le libellé « {target.libelle} ».",
        "Les rattachements aux structures des doublons sont ajoutés à la fonction gardée.",
    ]
    if frozen:
        lines.append(
            f"{frozen} situation(s) des mois clôturés gardent leur libellé (image figée) : "
            "les doublons concernés restent au catalogue."
        )
    else:
        lines.append("Les doublons sont ensuite retirés du catalogue.")
    return "\n".join(lines)


class FonctionMergeDialog(QDialog):
    """Choix de la fonction gardée et des doublons à y fusionner."""

    def __init__(self, parent: QWidget | None, rows: list[FonctionRefRow],
                 usage: dict[int, int], target: FonctionRefRow | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Fusionner des fonctions")
        self.setMinimumSize(560, 480)
        self._rows = sorted(rows, key=lambda r: r.libelle.casefold())
        self._usage = usage

        intro = QLabel(
            "Choisissez la fonction à garder, puis cochez ses doublons. Les fiches des mois ouverts "
            "et les affectations passent sur la fonction gardée ; les mois clôturés ne sont pas modifiés. "
            "Les variantes d'écriture proches sont listées en premier."
        )
        intro.setWordWrap(True)
        intro.setObjectName("gainPerteSummary")

        self._target = QComboBox()
        self._target.setEditable(True)
        self._target.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        for row in self._rows:
            self._target.addItem(self._label(row), row.id)
        if target is not None:
            index = self._target.findData(target.id)
            if index >= 0:
                self._target.setCurrentIndex(index)
        self._target.currentIndexChanged.connect(self._fill_sources)

        self._search = QLineEdit()
        self._search.setPlaceholderText("Filtrer les doublons (sans modifier les coches)…")
        self._search.setClearButtonEnabled(True)
        self._search.textChanged.connect(self._filter)

        self._list = QListWidget()
        self._list.setAlternatingRowColors(True)

        form = QFormLayout()
        form.addRow("Fonction gardée *", self._target)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Vérifier la fusion…")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Annuler")
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)

        lay = QVBoxLayout(self)
        lay.addWidget(intro)
        lay.addLayout(form)
        lay.addWidget(QLabel("Doublons à fusionner dans la fonction gardée *"))
        lay.addWidget(self._search)
        lay.addWidget(self._list, stretch=1)
        lay.addWidget(required_fields_note())
        lay.addWidget(buttons)
        self._fill_sources()

    def _label(self, row: FonctionRefRow) -> str:
        return f"{row.libelle}  ({self._usage.get(row.id, 0)} fiche(s) du mois)"

    def target(self) -> FonctionRefRow | None:
        fid = self._target.currentData()
        return next((r for r in self._rows if r.id == fid), None)

    def sources(self) -> list[FonctionRefRow]:
        chosen = []
        for i in range(self._list.count()):
            item = self._list.item(i)
            if item.checkState() == Qt.CheckState.Checked:
                fid = item.data(Qt.ItemDataRole.UserRole)
                chosen.extend(r for r in self._rows if r.id == fid)
        return chosen

    def _fill_sources(self) -> None:
        target = self.target()
        checked = {r.id for r in self.sources()} if self._list.count() else set()
        key = variant_key(target.libelle) if target else ""
        others = [r for r in self._rows if target is None or r.id != target.id]
        others.sort(key=lambda r: (variant_key(r.libelle) != key, r.libelle.casefold()))
        self._list.clear()
        for row in others:
            near = bool(key) and variant_key(row.libelle) == key
            item = QListWidgetItem(self._label(row) + ("   — variante proche" if near else ""))
            item.setData(Qt.ItemDataRole.UserRole, row.id)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if row.id in checked else Qt.CheckState.Unchecked)
            self._list.addItem(item)
        self._filter(self._search.text())

    def _filter(self, text: str) -> None:
        needle = normalize_search_text(text)
        for i in range(self._list.count()):
            item = self._list.item(i)
            self._list.setRowHidden(i, bool(needle) and needle not in normalize_search_text(item.text()))

    def _on_accept(self) -> None:
        if self.target() is None:
            QMessageBox.warning(self, "Fusion", "Choisissez la fonction à garder.")
            return
        if not self.sources():
            QMessageBox.warning(self, "Fusion", "Cochez au moins un doublon à fusionner.")
            return
        self.accept()
