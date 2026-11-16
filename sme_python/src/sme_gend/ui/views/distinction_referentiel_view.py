"""Médailles & décorations : qui est décoré (Attributions) et la liste officielle (Nomenclature).

Les attributions se saisissent ici (« Attribuer… ») ou dans le dossier de l'agent :
c'est le même enregistrement, avec le même contrôle des droits et le même journal.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from sme_gend.ui.widgets.required_note import required_fields_note
from sme_gend.models.distinction_ref import (
    DISTINCTION_KIND_DECORATION,
    DISTINCTION_KIND_MEDAILLE,
    DistinctionRefRow,
)
from sme_gend.services.distinction_nomenclature import (
    CATEGORIES,
    PRESEANCE_HELP,
    distinction_type_label,
    label_with_grade,
)
from sme_gend.services.referentiel_service import ReferentielService
from sme_gend.services.search_text import normalize_search_text
from sme_gend.ui.confirm_dialogs import confirm_yes_no
from sme_gend.ui.view_lifecycle import ViewDataState


def _fr_date(value) -> str:
    return value.strftime("%d/%m/%Y") if isinstance(value, date) else ""


def _fold(value) -> str:
    return normalize_search_text(str(value or "").casefold())


@dataclass(slots=True)
class NomenclatureEntry:
    kind: str
    ref: DistinctionRefRow
    agents: int = 0

    @property
    def type_label(self) -> str:
        return distinction_type_label(self.kind, self.ref.categorie)


@dataclass(slots=True)
class AttributionLine:
    id: int
    legacy_id: str
    noms: str
    kind: str
    ref_id: int
    libelle: str
    grade_distinction: str | None
    date_attribution: date | None
    numero_arrete: str | None
    grade: str = ""
    structure: str = ""


# ----------------------------------------------------------------------------- dialogues


class NomenclatureEntryDialog(QDialog):
    """Création / modification d'une entrée de la nomenclature."""

    def __init__(self, parent, *, existing: NomenclatureEntry | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Modifier la distinction" if existing else "Nouvelle distinction")
        self.setMinimumWidth(520)
        self._type = QComboBox()
        self._type.addItem("Ordre ou décoration", DISTINCTION_KIND_DECORATION)
        self._type.addItem("Médaille", DISTINCTION_KIND_MEDAILLE)
        self._long = QLineEdit()
        self._long.setPlaceholderText("Nom officiel complet, tel qu'au décret")
        self._long.setToolTip("Obligatoire, sauf si le nom court est renseigné (il est alors repris).")
        self._court = QLineEdit()
        self._court.setPlaceholderText("Nom affiché dans les listes (facultatif)")
        self._code = QLineEdit()
        self._code.setPlaceholderText("Abréviation unique, ex. OMC")
        self._cat = QComboBox()
        self._cat.setEditable(True)
        self._cat.addItems(["", *CATEGORIES])
        self._rang = QSpinBox()
        self._rang.setRange(0, 9999)
        self._rang.setSpecialValueText("—")
        self._rang.setToolTip(PRESEANCE_HELP)
        self._actif = QCheckBox("Proposée lors d'une nouvelle attribution")
        self._actif.setChecked(True)
        if existing:
            self._type.setCurrentIndex(self._type.findData(existing.kind))
            self._type.setEnabled(False)  # l'entrée reste dans sa table (attributions liées)
            ref = existing.ref
            self._long.setText(ref.libelle_long or "")
            self._court.setText(ref.libelle_court or "")
            self._code.setText(ref.code)
            self._cat.setCurrentText(ref.categorie or "")
            self._rang.setValue(ref.ordre_preseance or 0)
            self._actif.setChecked(ref.actif)
        form = QFormLayout()
        form.addRow("Type", self._type)
        form.addRow("Nom officiel *", self._long)
        form.addRow("Nom court", self._court)
        form.addRow("Code *", self._code)
        form.addRow("Catégorie", self._cat)
        form.addRow("Rang (préséance)", self._rang)
        form.addRow("", self._actif)
        help_label = QLabel(PRESEANCE_HELP)
        help_label.setWordWrap(True)
        help_label.setObjectName("mutedHint")
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self._accept)
        bb.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(required_fields_note())
        lay.addWidget(help_label)
        lay.addWidget(bb)

    def _accept(self) -> None:
        if not self._long.text().strip() and not self._court.text().strip():
            QMessageBox.warning(self, "Distinction", "Le nom officiel est obligatoire.")
            return
        if not self._code.text().strip():
            QMessageBox.warning(self, "Distinction", "Le code est obligatoire (abréviation unique).")
            return
        self.accept()

    def kind(self) -> str:
        return str(self._type.currentData())

    def values(self) -> dict:
        long_ = self._long.text().strip() or None
        return {
            "code": self._code.text().strip().upper(),
            "libelle_court": self._court.text().strip() or long_,
            "libelle_long": long_ or self._court.text().strip() or None,
            "categorie": self._cat.currentText().strip() or None,
            "ordre_preseance": self._rang.value() or None,
            "actif": self._actif.isChecked(),
        }


class AgentPickerDialog(QDialog):
    """Choix d'un agent de la liste générale (mois consulté)."""

    def __init__(self, parent, rows) -> None:
        super().__init__(parent)
        self.setWindowTitle("Choisir l'agent")
        self.resize(560, 520)
        self._rows = list(rows)
        self._search = QLineEdit()
        self._search.setPlaceholderText("Nom, N°, matricule, grade, structure…")
        self._search.setClearButtonEnabled(True)
        self._list = QListWidget()
        self._list.itemDoubleClicked.connect(lambda _item: self._accept())
        self._search.textChanged.connect(self._fill)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self._accept)
        bb.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addWidget(self._search)
        lay.addWidget(self._list, stretch=1)
        lay.addWidget(bb)
        self._fill()
        self._search.setFocus()

    def _fill(self, *_args) -> None:
        words = _fold(self._search.text()).split()
        self._list.clear()
        shown = 0
        for index, row in enumerate(self._rows):
            text = f"{row.noms or '—'}  ·  {row.grade or ''}  ·  {row.structure or ''}  ·  N° {row.id}"
            haystack = _fold(" ".join(str(v or "") for v in (row.noms, row.id, row.grade, row.structure,
                                                           row.matricule_militaire, row.matricule_solde)))
            if all(w in haystack for w in words):
                item = QListWidgetItem(text)
                item.setData(Qt.ItemDataRole.UserRole, index)
                self._list.addItem(item)
                shown += 1
                if shown >= 300:
                    break
        if self._list.count():
            self._list.setCurrentRow(0)

    def _accept(self) -> None:
        if self._list.currentItem() is None:
            return
        self.accept()

    def selected(self):
        item = self._list.currentItem()
        return self._rows[item.data(Qt.ItemDataRole.UserRole)] if item else None


# ----------------------------------------------------------------------------- vue


class DistinctionsView(QWidget):
    """Médailles et décorations — attributions aux agents et nomenclature officielle."""

    ATTR_HEADERS = ["N°", "Nom", "Grade", "Structure", "Distinction", "Date", "N° décret / arrêté"]
    NOM_HEADERS = ["Type", "Distinction", "Code", "Catégorie", "Rang", "Agents", "Proposée"]

    def __init__(self, service: ReferentielService, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("DistinctionsView")
        self._service = service
        self._view_data = ViewDataState(stale=True)
        self._entries: list[NomenclatureEntry] = []
        self._lines: list[AttributionLine] = []
        self._shown_lines: list[AttributionLine] = []
        self._shown_entries: list[NomenclatureEntry] = []
        self._personnel_rows: dict[str, object] = {}

        hint = QLabel(
            "Ordres, décorations et médailles de la République du Congo. "
            "<b>Attributions</b> : agents décorés (également visibles dans leur dossier). "
            "<b>Nomenclature</b> : liste officielle des distinctions."
        )
        hint.setWordWrap(True)
        hint.setTextFormat(Qt.TextFormat.RichText)
        self._lbl_stats = QLabel("")
        self._lbl_stats.setObjectName("gainPerteCount")
        head = QHBoxLayout()
        head.addWidget(hint, stretch=1)
        head.addWidget(self._lbl_stats)

        self._tabs = QTabWidget()
        self._tabs.addTab(self._build_attributions_tab(), "Attributions")
        self._tabs.addTab(self._build_nomenclature_tab(), "Nomenclature")

        lay = QVBoxLayout(self)
        lay.addLayout(head)
        lay.addWidget(self._tabs, stretch=1)

    # ---------------------------------------------------------------- construction
    @staticmethod
    def _table(headers: list[str], stretch_column: int) -> QTableWidget:
        table = QTableWidget(0, len(headers))
        table.setHorizontalHeaderLabels(headers)
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        table.setAlternatingRowColors(True)
        table.verticalHeader().setVisible(False)
        header = table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(stretch_column, QHeaderView.ResizeMode.Stretch)
        return table

    def _build_attributions_tab(self) -> QWidget:
        tab = QWidget()
        self._attr_search = QLineEdit()
        self._attr_search.setPlaceholderText("Rechercher un agent, une distinction, un n° de décret…")
        self._attr_search.setClearButtonEnabled(True)
        self._attr_search.textChanged.connect(self._fill_attributions)
        self._attr_filter = QComboBox()
        self._attr_filter.setMinimumWidth(260)
        self._attr_filter.currentIndexChanged.connect(self._fill_attributions)
        self._btn_attribuer = QPushButton("Attribuer…")
        self._btn_attribuer.setObjectName("gainPerteBtnPrimary")
        self._btn_attribuer.setToolTip("Choisir un agent puis la distinction reçue.")
        self._btn_attribuer.clicked.connect(self._on_attribuer)
        self._btn_dossier = QPushButton("Ouvrir le dossier")
        self._btn_dossier.setToolTip("Dossier de l'agent : modifier ou supprimer une attribution.")
        self._btn_dossier.clicked.connect(self._on_open_dossier)
        self._btn_reload = QPushButton("Actualiser")
        self._btn_reload.clicked.connect(self.reload)
        bar = QHBoxLayout()
        bar.addWidget(self._attr_search, stretch=1)
        bar.addWidget(self._attr_filter)
        bar.addWidget(self._btn_attribuer)
        bar.addWidget(self._btn_dossier)
        bar.addWidget(self._btn_reload)
        self._attr_table = self._table(self.ATTR_HEADERS, 4)
        self._attr_table.doubleClicked.connect(lambda _i: self._on_open_dossier())
        self._attr_empty = QLabel(
            "Aucune attribution enregistrée. Utilisez « Attribuer… » ou le dossier de l'agent "
            "(onglet Dossier complet → Médailles et décorations)."
        )
        self._attr_empty.setWordWrap(True)
        self._attr_empty.setObjectName("mutedHint")
        lay = QVBoxLayout(tab)
        lay.addLayout(bar)
        lay.addWidget(self._attr_empty)
        lay.addWidget(self._attr_table, stretch=1)
        return tab

    def _build_nomenclature_tab(self) -> QWidget:
        tab = QWidget()
        self._nom_search = QLineEdit()
        self._nom_search.setPlaceholderText("Rechercher…")
        self._nom_search.setClearButtonEnabled(True)
        self._nom_search.textChanged.connect(self._fill_nomenclature)
        self._btn_new = QPushButton("Nouvelle…")
        self._btn_new.clicked.connect(self._on_new_entry)
        self._btn_edit = QPushButton("Modifier…")
        self._btn_edit.clicked.connect(self._on_edit_entry)
        self._btn_del = QPushButton("Supprimer…")
        self._btn_del.clicked.connect(self._on_delete_entry)
        bar = QHBoxLayout()
        bar.addWidget(self._nom_search, stretch=1)
        for button in (self._btn_new, self._btn_edit, self._btn_del):
            bar.addWidget(button)
        self._nom_table = self._table(self.NOM_HEADERS, 1)
        self._nom_table.doubleClicked.connect(lambda _i: self._show_holders())
        note = QLabel(PRESEANCE_HELP + " Double-clic : agents titulaires de la distinction.")
        note.setWordWrap(True)
        note.setObjectName("mutedHint")
        lay = QVBoxLayout(tab)
        lay.addLayout(bar)
        lay.addWidget(self._nom_table, stretch=1)
        lay.addWidget(note)
        return tab

    # ---------------------------------------------------------------- cycle de vie
    def mark_dirty(self) -> None:
        self._view_data.mark_stale()

    def mark_view_stale(self) -> None:
        self.mark_dirty()

    def on_page_activated(self) -> None:
        if self._view_data.needs_load():
            self.reload()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if hasattr(event, "spontaneous") and event.spontaneous():
            return
        self.on_page_activated()

    def apply_runtime_after_config_change(self) -> None:
        self._view_data.mark_stale()
        if self.isVisible():
            self.reload()

    # ---------------------------------------------------------------- données
    def _load(self) -> tuple[list[NomenclatureEntry], list[AttributionLine], dict]:
        from sme_gend.repositories.mysql_distinction_repository import MySQLDistinctionRepository
        from sme_gend.services.personnel_service import PersonnelService

        settings = self._service.settings
        if not self._service.ensure_distinctions_initialized():
            raise RuntimeError("Tables des distinctions indisponibles : vérifiez la connexion MySQL.")
        repo = MySQLDistinctionRepository(settings)
        counts = repo.attribution_counts()
        entries = [NomenclatureEntry(DISTINCTION_KIND_DECORATION, r, counts.get(("decoration", r.id), 0))
                   for r in self._service.decorations()]
        entries += [NomenclatureEntry(DISTINCTION_KIND_MEDAILLE, r, counts.get(("medaille", r.id), 0))
                    for r in self._service.medailles()]
        lines = [AttributionLine(int(r[0]), str(r[1] or ""), str(r[2] or ""), str(r[3]), int(r[4]),
                                 str(r[5] or ""), r[6], r[7], r[8])
                 for r in repo.list_all_attributions()]
        people: dict = {}
        if lines:
            try:
                people = {str(row.satellite_join_key() or row.id): row
                          for row in PersonnelService(settings).liste_complete()}
            except Exception:
                people = {}
        for line in lines:
            person = people.get(line.legacy_id)
            if person is not None:
                line.grade = person.grade or ""
                line.structure = person.structure or ""
        return entries, lines, people

    def reload(self) -> None:
        from sme_gend.ui.bg_task import run_in_background

        self._btn_reload.setEnabled(False)

        def done(result) -> None:
            self._entries, self._lines, self._personnel_rows = result
            self._btn_reload.setEnabled(True)
            self._fill_filter()
            self._fill_attributions()
            self._fill_nomenclature()
            self._view_data.finish_load()

        def failed(exc: BaseException) -> None:
            self._btn_reload.setEnabled(True)
            QMessageBox.critical(self, "Médailles & décorations", str(exc))

        run_in_background(self, self._load, done, on_error=failed)

    # ---------------------------------------------------------------- affichage
    def _fill_filter(self) -> None:
        current = self._attr_filter.currentData()
        self._attr_filter.blockSignals(True)
        self._attr_filter.clear()
        self._attr_filter.addItem("Toutes les distinctions", None)
        for entry in self._entries:
            if entry.agents:
                self._attr_filter.addItem(entry.ref.display_label(), f"{entry.kind}:{entry.ref.id}")
        index = self._attr_filter.findData(current)
        self._attr_filter.setCurrentIndex(index if index >= 0 else 0)
        self._attr_filter.blockSignals(False)

    def _fill_attributions(self, *_args) -> None:
        words = _fold(self._attr_search.text()).split()
        wanted = self._attr_filter.currentData()
        self._shown_lines = [
            line for line in self._lines
            if (not wanted or f"{line.kind}:{line.ref_id}" == wanted)
            and all(w in _fold(" ".join((line.legacy_id, line.noms, line.grade, line.structure, line.libelle,
                                         line.grade_distinction or "", line.numero_arrete or "")))
                    for w in words)
        ]
        table = self._attr_table
        table.setSortingEnabled(False)
        table.setRowCount(len(self._shown_lines))
        for r, line in enumerate(self._shown_lines):
            values = (line.legacy_id, line.noms, line.grade, line.structure,
                      label_with_grade(line.libelle, line.grade_distinction),
                      _fr_date(line.date_attribution), line.numero_arrete or "")
            for c, text in enumerate(values):
                item = QTableWidgetItem(text)
                item.setData(Qt.ItemDataRole.UserRole, r)
                table.setItem(r, c, item)
        self._attr_empty.setVisible(not self._lines)
        agents = len({line.legacy_id for line in self._lines})
        self._lbl_stats.setText(
            f"{len(self._lines)} attribution(s) · {agents} agent(s) décoré(s) · "
            f"{len(self._entries)} distinction(s) dans la nomenclature"
        )

    def _fill_nomenclature(self, *_args) -> None:
        words = _fold(self._nom_search.text()).split()
        self._shown_entries = [
            e for e in self._entries
            if all(w in _fold(" ".join((e.type_label, e.ref.code, e.ref.libelle_court or "",
                                        e.ref.libelle_long or "", e.ref.categorie or ""))) for w in words)
        ]
        table = self._nom_table
        table.setRowCount(len(self._shown_entries))
        for r, entry in enumerate(self._shown_entries):
            ref = entry.ref
            values = (entry.type_label, ref.libelle_long or ref.display_label(), ref.code, ref.categorie or "",
                      "" if ref.ordre_preseance is None else str(ref.ordre_preseance), str(entry.agents),
                      "Oui" if ref.actif else "Non")
            for c, text in enumerate(values):
                item = QTableWidgetItem(text)
                if c in (4, 5):
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                table.setItem(r, c, item)

    # ---------------------------------------------------------------- attributions
    def _selected_line(self) -> AttributionLine | None:
        rows = self._attr_table.selectionModel().selectedRows()
        if not rows:
            return None
        item = self._attr_table.item(rows[0].row(), 0)
        index = item.data(Qt.ItemDataRole.UserRole) if item else None
        return self._shown_lines[index] if index is not None and 0 <= index < len(self._shown_lines) else None

    def _personnel(self):
        from sme_gend.services.personnel_service import PersonnelService

        return PersonnelService(self._service.settings)

    def _on_attribuer(self) -> None:
        from sme_gend.services.agent_dossier_service import AgentDossierService
        from sme_gend.ui.agent_distinction_edit_dialog import AgentDistinctionEditDialog

        try:
            rows = list(self._personnel_rows.values()) or self._personnel().liste_complete()
        except Exception as exc:
            QMessageBox.critical(self, "Attribuer", f"Liste des agents indisponible :\n{exc}")
            return
        picker = AgentPickerDialog(self, sorted(rows, key=lambda r: (r.noms or "").casefold()))
        if picker.exec() != QDialog.DialogCode.Accepted or picker.selected() is None:
            return
        agent = picker.selected()
        meds = self._service.medailles(actif_only=True)
        decs = self._service.decorations(actif_only=True)
        dialog = AgentDistinctionEditDialog(self, medailles=meds, decorations=decs, agent_label=agent.noms)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            AgentDossierService(self._service.settings).add_distinction(agent, **dialog.values())
        except Exception as exc:
            QMessageBox.critical(self, "Attribuer", str(exc))
            return
        self.reload()

    def _on_open_dossier(self) -> None:
        line = self._selected_line()
        if line is None:
            QMessageBox.information(self, "Médailles & décorations", "Sélectionnez une attribution.")
            return
        row = self._personnel_rows.get(line.legacy_id)
        if row is None:
            QMessageBox.information(
                self, "Médailles & décorations",
                f"{line.noms} ne figure pas dans la liste du mois consulté : ouvrez son dossier depuis la liste générale.",
            )
            return

        def open_later() -> None:
            from sme_gend.ui.personnel_dossier_open import open_personnel_dossier_dialog

            open_personnel_dossier_dialog(self, row, self._service, self._personnel())
            self.reload()

        QTimer.singleShot(0, open_later)

    # ---------------------------------------------------------------- nomenclature
    def _selected_entry(self) -> NomenclatureEntry | None:
        rows = self._nom_table.selectionModel().selectedRows()
        if not rows:
            return None
        index = rows[0].row()
        return self._shown_entries[index] if 0 <= index < len(self._shown_entries) else None

    def _write(self, kind: str, action: str, *args, **values) -> bool:
        name = {"insert": "{}_insert", "update": "{}_update", "delete": "{}_delete"}[action]
        method = getattr(self._service, name.format("medaille" if kind == DISTINCTION_KIND_MEDAILLE else "decoration"))
        try:
            method(*args, **values)
        except Exception as exc:
            text = str(exc)
            if "Duplicate" in text or "1062" in text:
                text = "Ce code est déjà utilisé par une autre distinction."
            QMessageBox.critical(self, "Nomenclature", text)
            return False
        return True

    def _on_new_entry(self) -> None:
        dialog = NomenclatureEntryDialog(self)
        if dialog.exec() == QDialog.DialogCode.Accepted and self._write(dialog.kind(), "insert", **dialog.values()):
            self.reload()

    def _on_edit_entry(self) -> None:
        entry = self._selected_entry()
        if entry is None:
            QMessageBox.information(self, "Nomenclature", "Sélectionnez une distinction.")
            return
        dialog = NomenclatureEntryDialog(self, existing=entry)
        if dialog.exec() == QDialog.DialogCode.Accepted and self._write(entry.kind, "update", entry.ref.id,
                                                                        **dialog.values()):
            self.reload()

    def _on_delete_entry(self) -> None:
        entry = self._selected_entry()
        if entry is None:
            QMessageBox.information(self, "Nomenclature", "Sélectionnez une distinction.")
            return
        name = entry.ref.display_label()
        if entry.agents:
            if not entry.ref.actif:
                QMessageBox.information(self, "Nomenclature",
                                        f"« {name} » est portée par {entry.agents} agent(s) : elle ne peut pas "
                                        "être supprimée. Elle n'est déjà plus proposée.")
                return
            if confirm_yes_no(self, "Nomenclature",
                              f"« {name} » est portée par {entry.agents} agent(s) : elle ne peut pas être supprimée.\n\n"
                              "La retirer des propositions (les attributions existantes restent) ?",
                              default_no=True):
                ref = entry.ref
                if self._write(entry.kind, "update", ref.id, code=ref.code, libelle_court=ref.libelle_court,
                               libelle_long=ref.libelle_long, categorie=ref.categorie,
                               ordre_preseance=ref.ordre_preseance, actif=False):
                    self.reload()
            return
        if confirm_yes_no(self, "Nomenclature", f"Supprimer « {name} » de la nomenclature ?", default_no=True):
            if self._write(entry.kind, "delete", entry.ref.id):
                self.reload()

    def _show_holders(self) -> None:
        entry = self._selected_entry()
        if entry is None:
            return
        index = self._attr_filter.findData(f"{entry.kind}:{entry.ref.id}")
        if index < 0:
            QMessageBox.information(self, "Nomenclature",
                                    f"Aucun agent ne porte « {entry.ref.display_label()} ».")
            return
        self._attr_search.clear()
        self._attr_filter.setCurrentIndex(index)
        self._tabs.setCurrentIndex(0)
