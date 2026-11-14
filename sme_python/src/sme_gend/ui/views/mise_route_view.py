"""Instance de mise en route — agents en position « Inst Mise Route » et leur fiche du mois.

Même fonctionnement que les modules Missions, Désertions, Malades & Punis : période
consultée, recherche, filtre structure, fiche à droite, retour à « Présent » des lignes
cochées et export Excel. La fiche (destination, date, référence, observation) est portée
par la ligne carrière du mois ; l'observation est reprise d'Access (TabMiseRoute.OBS).
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from sme_gend.config.settings import Settings
from sme_gend.config.sme_context import load_sme_context
from sme_gend.models.liste_generale import ListeGeneraleRow
from sme_gend.models.numerique_satellite import MiseRouteDetail
from sme_gend.repositories.liste_generale_repository import ListeGeneraleRepository
from sme_gend.repositories.numerique_satellite_repository import NumeriqueSatelliteRepository
from sme_gend.services.mise_route_export import export_mise_route_workbook
from sme_gend.services.numerique_padmin import PADMIN_INST_MR
from sme_gend.services.personnel_list_order import GradeSortHelper
from sme_gend.services.position_codes import position_code
from sme_gend.ui.bg_task import run_in_background
from sme_gend.ui.confirm_dialogs import confirm_overwrite_file, confirm_yes_no
from sme_gend.ui.grade_sort_table_item import GradeSortTableWidgetItem, grade_sort_helper_from_settings
from sme_gend.ui.view_lifecycle import ViewDataState
from sme_gend.ui.widgets.date_input import FrenchDateEdit

_MOIS_FR = (
    "Janvier", "Février", "Mars", "Avril", "Mai", "Juin",
    "Juillet", "Août", "Septembre", "Octobre", "Novembre", "Décembre",
)
HEADERS = ("✓", "Nom", "Grade", "Structure", "Padmin", "Destination",
           "Date mise en route", "Référence", "Observation", "Id liste")
COL_ID = HEADERS.index("Id liste")


def _parse_ym(ym: str) -> tuple[int, int] | None:
    try:
        y_s, m_s = (ym or "").strip().split("-", 1)
        y, m = int(y_s), int(m_s)
        if 1 <= m <= 12:
            return y, m
    except (ValueError, TypeError):
        pass
    return None


def is_mise_route_row(r: ListeGeneraleRow) -> bool:
    return position_code(r.position_admin) == "inst_mr"


def _chip(label: str, count: int) -> str:
    return (
        "<span style='background:#6a1b9a;color:#ffffff;padding:3px 10px;"
        f"border-radius:10px;font-size:11px;font-weight:600;'>{label} : {count}</span>"
    )


class MiseRouteView(QWidget):
    def __init__(self, settings: Settings, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._settings = settings
        self._view_mois: str | None = None
        self._mois_catalog: list[str] = []
        self._scoped_settings: Settings = settings
        self._liste = ListeGeneraleRepository(settings)
        self._sat = NumeriqueSatelliteRepository(settings)
        self._view_data = ViewDataState(stale=True)
        self._rows_all: list[ListeGeneraleRow] = []
        self._rows: list[ListeGeneraleRow] = []
        self._details: dict[str, MiseRouteDetail] = {}
        self._checked: set[str] = set()
        self._grade_sort: GradeSortHelper | None = None
        self._can_edit = True
        self._request_generation = 0

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 8, 12, 8)
        root.setSpacing(5)
        self._summary = QLabel()
        self._summary.setObjectName("gainPerteSummary")
        self._summary.setWordWrap(True)
        self._summary.hide()
        root.addWidget(self._summary)
        self._lock_banner = QLabel()
        self._lock_banner.setObjectName("gainPerteLockBanner")
        self._lock_banner.setWordWrap(True)
        self._lock_banner.hide()
        root.addWidget(self._lock_banner)

        top_bar = QFrame()
        top_bar.setObjectName("gainPerteTopBar")
        period_row = QHBoxLayout(top_bar)
        period_row.setContentsMargins(8, 6, 8, 6)
        period_row.addWidget(QLabel("Période"))
        self._combo_annee = QComboBox()
        self._combo_annee.setMinimumWidth(92)
        self._combo_annee.currentIndexChanged.connect(self._on_annee_changed)
        period_row.addWidget(self._combo_annee)
        period_row.addWidget(QLabel("Mois"))
        self._combo_mois = QComboBox()
        self._combo_mois.setMinimumWidth(128)
        self._combo_mois.currentIndexChanged.connect(lambda _i: self._on_period_changed())
        period_row.addWidget(self._combo_mois)
        self._lbl_mois_actif_ref = QLabel()
        self._lbl_mois_actif_ref.setObjectName("gainPerteCount")
        period_row.addWidget(self._lbl_mois_actif_ref)
        period_row.addSpacing(12)
        self._chip = QLabel()
        self._chip.setTextFormat(Qt.TextFormat.RichText)
        period_row.addWidget(self._chip)
        period_row.addStretch()
        self._count_lbl = QLabel()
        self._count_lbl.setObjectName("gainPerteCount")
        period_row.addWidget(self._count_lbl)
        root.addWidget(top_bar)

        action_bar = QFrame()
        action_bar.setObjectName("gainPerteToolbar")
        ab = QHBoxLayout(action_bar)
        ab.setContentsMargins(8, 6, 8, 6)
        self._search = QLineEdit()
        self._search.setObjectName("gainPerteSearch")
        self._search.setPlaceholderText("Nom, grade, structure, destination, référence…")
        self._search.setClearButtonEnabled(True)
        self._search.textChanged.connect(self._apply_filters)
        self._filter_structure = QComboBox()
        self._filter_structure.setMinimumWidth(180)
        self._filter_structure.addItem("Toutes les structures", None)
        self._filter_structure.currentIndexChanged.connect(self._apply_filters)
        self._lbl_checked = QLabel("0 coché(s)")
        self._lbl_checked.setObjectName("gainPerteCount")
        self._btn_select_all = QPushButton("Tout cocher")
        self._btn_select_all.clicked.connect(self._toggle_select_all_visible)
        self._btn_present = QPushButton("Remettre à Présent (cochés)")
        self._btn_present.setToolTip("Arrivée à destination : repasse en « Présent » les agents cochés.")
        self._btn_present.clicked.connect(self._reset_checked_to_present)
        self._btn_refresh = QPushButton("Rafraîchir")
        self._btn_refresh.clicked.connect(self._reload_lists)
        self._btn_export = QPushButton("Exporter…")
        self._btn_export.clicked.connect(self._on_export)
        for widget in (QLabel("Rechercher"),):
            ab.addWidget(widget)
        ab.addWidget(self._search, stretch=1)
        for widget in (self._filter_structure, self._lbl_checked, self._btn_select_all,
                       self._btn_present, self._btn_refresh, self._btn_export):
            ab.addWidget(widget)
        root.addWidget(action_bar)

        split = QSplitter(Qt.Orientation.Horizontal)
        split.setChildrenCollapsible(False)
        self._tbl = QTableWidget()
        self._tbl.setObjectName("gainPerteTable")
        self._tbl.setColumnCount(len(HEADERS))
        self._tbl.setHorizontalHeaderLabels(list(HEADERS))
        hh = self._tbl.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        hh.setSectionResizeMode(HEADERS.index("Observation"), QHeaderView.ResizeMode.Stretch)
        self._tbl.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._tbl.setSelectionMode(QTableWidget.SelectionMode.ExtendedSelection)
        self._tbl.setAlternatingRowColors(True)
        self._tbl.verticalHeader().setVisible(False)
        self._tbl.setSortingEnabled(True)
        self._tbl.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._tbl.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._tbl.setMinimumHeight(280)
        self._tbl.itemSelectionChanged.connect(self._on_select)
        self._tbl.itemChanged.connect(self._on_item_changed)
        split.addWidget(self._tbl)

        form_box = QGroupBox("Fiche mise en route")
        form_box.setObjectName("limiteAgeDetailGroup")
        form_box.setMinimumWidth(300)
        form_box.setMaximumWidth(380)
        box = QVBoxLayout(form_box)
        box.setContentsMargins(12, 14, 12, 12)
        box.setSpacing(10)
        self._lbl_agent = QLabel("Aucune ligne sélectionnée")
        self._lbl_agent.setObjectName("gainPerteCount")
        self._lbl_agent.setWordWrap(True)
        bold = self._lbl_agent.font()
        bold.setBold(True)
        self._lbl_agent.setFont(bold)
        box.addWidget(self._lbl_agent)
        ident = QFormLayout()
        ident.setRowWrapPolicy(QFormLayout.RowWrapPolicy.DontWrapRows)
        ident.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        ident.setVerticalSpacing(4)
        self._lbl_grade = QLabel("—")
        self._lbl_structure = QLabel("—")
        self._lbl_structure.setWordWrap(True)
        ident.addRow("Grade :", self._lbl_grade)
        ident.addRow("Structure :", self._lbl_structure)
        box.addLayout(ident)
        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.HLine)
        sep.setFrameShadow(QFrame.Shadow.Sunken)
        box.addWidget(sep)
        fields = QFormLayout()
        fields.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        fields.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        fields.setVerticalSpacing(8)
        self._f_destination = QLineEdit()
        self._f_destination.setMaxLength(256)
        self._f_destination.setPlaceholderText("Unité / lieu de destination")
        self._f_date = FrenchDateEdit(optional=True)
        self._f_date.setToolTip("Date de mise en route (facultative)")
        self._f_reference = QLineEdit()
        self._f_reference.setMaxLength(256)
        self._f_reference.setPlaceholderText("Décision, note de service… (facultatif)")
        self._f_obs = QTextEdit()
        self._f_obs.setAcceptRichText(False)
        self._f_obs.setMinimumHeight(80)
        self._f_obs.setMaximumHeight(130)
        fields.addRow("Destination :", self._f_destination)
        fields.addRow("Date de mise en route :", self._f_date)
        fields.addRow("Référence :", self._f_reference)
        fields.addRow("Observation :", self._f_obs)
        box.addLayout(fields)
        self._btn_save = QPushButton("Enregistrer la fiche")
        self._btn_save.setObjectName("gainPerteBtnPrimary")
        self._btn_save.setToolTip("Enregistre la fiche de la ligne sélectionnée, pour le mois consulté.")
        self._btn_save.clicked.connect(self._save_fiche)
        box.addWidget(self._btn_save)
        box.addStretch(1)
        split.addWidget(form_box)
        split.setStretchFactor(0, 5)
        split.setStretchFactor(1, 1)
        split.setSizes([800, 340])
        root.addWidget(split, stretch=1)

    # ----- cycle de vie (identique aux autres modules) -----
    def mark_dirty(self) -> None:
        self._view_data.mark_stale()

    def mark_view_stale(self) -> None:
        self.mark_dirty()

    def on_page_activated(self) -> None:
        self._refresh_action_state()
        if self._view_data.needs_load():
            self._reload_lists_async()

    def apply_runtime_settings(self, settings: Settings) -> None:
        self._settings = settings
        self._view_mois = None
        self._rebind_repositories()
        self._grade_sort = None
        self._view_data.mark_stale()
        if self.isVisible():
            self._reload_lists_async()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if hasattr(event, "spontaneous") and event.spontaneous():
            return
        self.on_page_activated()

    def _rebind_repositories(self) -> None:
        from sme_gend.config.liste_generale_scope import settings_for_chosen_export_mois

        self._scoped_settings = settings_for_chosen_export_mois(self._settings, self._view_mois)
        self._liste = ListeGeneraleRepository(self._scoped_settings)
        self._sat = NumeriqueSatelliteRepository(self._scoped_settings)

    # ----- période -----
    def _period_label(self) -> str:
        target = self._view_mois or (load_sme_context().mois_actif or "").strip()
        p = _parse_ym(target) if target else None
        return f"{_MOIS_FR[p[1] - 1]} {p[0]}" if p else "Mois actif"

    def _on_annee_changed(self, _index: int) -> None:
        prev = self._combo_mois.currentData()
        self._combo_mois.blockSignals(True)
        self._combo_mois.clear()
        self._fill_mois_combo(prev)
        self._combo_mois.blockSignals(False)
        self._on_period_changed()

    def _on_period_changed(self) -> None:
        year, month = self._combo_annee.currentData(), self._combo_mois.currentData()
        self._view_mois = f"{int(year):04d}-{int(month):02d}" if year and month else None
        self._rebind_repositories()
        self._view_data.mark_stale()
        self._reload_lists_async()

    def _fill_mois_combo(self, target_month: int | None) -> None:
        year = self._combo_annee.currentData()
        for m in range(1, 13):
            ym = f"{int(year):04d}-{m:02d}" if year else ""
            self._combo_mois.addItem(f"{_MOIS_FR[m - 1]} •" if ym in self._mois_catalog else _MOIS_FR[m - 1], m)
        idx = self._combo_mois.findData(target_month)
        self._combo_mois.setCurrentIndex(idx if idx >= 0 else 0)

    def _rebuild_period_combos(self) -> None:
        mois_actif = (load_sme_context().mois_actif or "").strip()
        years = {p[0] for ym in self._mois_catalog if (p := _parse_ym(ym))}
        target = self._view_mois or mois_actif or None
        tp = _parse_ym(target) if target else None
        if tp:
            years.add(tp[0])
        self._combo_annee.blockSignals(True)
        self._combo_mois.blockSignals(True)
        self._combo_annee.clear()
        for y in sorted(years, reverse=True):
            self._combo_annee.addItem(str(y), y)
        if tp:
            self._combo_annee.setCurrentIndex(max(0, self._combo_annee.findData(tp[0])))
        self._combo_mois.clear()
        self._fill_mois_combo(tp[1] if tp else None)
        self._combo_annee.blockSignals(False)
        self._combo_mois.blockSignals(False)
        year, month = self._combo_annee.currentData(), self._combo_mois.currentData()
        self._view_mois = f"{int(year):04d}-{int(month):02d}" if year and month else None
        p = _parse_ym(mois_actif) if mois_actif else None
        self._lbl_mois_actif_ref.setText(f"(mois actif : {_MOIS_FR[p[1] - 1]} {p[0]})" if p else "")

    # ----- chargement -----
    def _reload_lists(self) -> None:
        if not confirm_yes_no(self, "Rafraîchir", "Recharger depuis la base ?", default_no=True):
            return
        self._view_data.mark_stale()
        self._reload_lists_async()

    def _reload_lists_async(self, *, preserve_checked: bool = False) -> None:
        if not self._view_data.needs_load():
            return
        self._request_generation += 1
        generation, revision = self._request_generation, self._view_data.revision
        liste, sat, base, month = self._liste, self._sat, self._settings, self._view_mois

        def is_current():
            return (generation == self._request_generation and revision == self._view_data.revision
                    and base is self._settings and month == self._view_mois)

        kept = set(self._checked) if preserve_checked else set()
        self._rows_all, self._rows, self._details = [], [], {}
        self._checked.clear()
        self._apply_filters()
        self._refresh_action_state()
        self._summary.setText("Chargement des mises en route du mois sélectionné…")
        self._summary.show()

        def work():
            rows = [r for r in liste.fetch_all() if is_mise_route_row(r)]
            details = sat.load_mises_en_route(r.id for r in rows)
            try:
                from sme_gend.config.liste_generale_scope import list_available_export_mois

                catalog = list_available_export_mois(base)
            except Exception:
                catalog = []
            return rows, details, catalog

        def done(result: tuple) -> None:
            if not is_current():
                return
            rows, details, catalog = result
            self._mois_catalog = catalog
            self._rebuild_period_combos()
            self._rows_all, self._details = rows, details
            self._checked.update(kept.intersection(r.id for r in rows if r.id))
            self._apply_filters()
            self._view_data.finish_load()
            self._refresh_action_state()

        def failed(error):
            if is_current():
                self._view_data.fail_load()
                self._summary.setText("Lecture impossible. Actualisez pour réessayer.")
                self._summary.show()
                QMessageBox.warning(self, "Instance de mise en route", str(error))

        run_in_background(self, work, done, on_error=failed)

    # ----- affichage -----
    def _detail(self, row: ListeGeneraleRow) -> MiseRouteDetail:
        return self._details.get(str(row.id or "")) or MiseRouteDetail()

    def _ensure_grade_sort(self) -> GradeSortHelper:
        if self._grade_sort is None:
            self._grade_sort = grade_sort_helper_from_settings(self._settings)
        return self._grade_sort

    def _apply_filters(self) -> None:
        selected = self._filter_structure.currentData()
        structures = sorted({(r.structure or "").strip() for r in self._rows_all if (r.structure or "").strip()},
                            key=str.casefold)
        self._filter_structure.blockSignals(True)
        self._filter_structure.clear()
        self._filter_structure.addItem("Toutes les structures", None)
        for s in structures:
            self._filter_structure.addItem(s, s)
        self._filter_structure.setCurrentIndex(max(0, self._filter_structure.findData(selected)))
        self._filter_structure.blockSignals(False)
        selected = self._filter_structure.currentData()
        words = self._search.text().casefold().split()

        def matches(r: ListeGeneraleRow) -> bool:
            d = self._detail(r)
            text = " ".join(str(v or "") for v in (r.noms, r.grade, r.structure, r.matricule_militaire,
                                                   d.destination, d.reference, d.observation)).casefold()
            return all(w in text for w in words)

        self._rows = [r for r in self._rows_all
                      if matches(r) and (selected is None or (r.structure or "").strip() == selected)]
        self._fill_table()
        self._summary.hide()
        self._chip.setText(_chip("Instances de mise en route", len(self._rows_all)))
        self._count_lbl.setText(f"{self._period_label()} — {len(self._rows)} ligne(s) visibles")

    def _fill_table(self) -> None:
        gh = self._ensure_grade_sort()
        self._tbl.setSortingEnabled(False)
        self._tbl.blockSignals(True)
        self._tbl.setRowCount(len(self._rows))
        for i, r in enumerate(self._rows):
            rid = r.id or ""
            d = self._detail(r)
            chk = QTableWidgetItem("")
            chk.setData(Qt.ItemDataRole.UserRole, rid)
            chk.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsUserCheckable)
            chk.setCheckState(Qt.CheckState.Checked if rid in self._checked else Qt.CheckState.Unchecked)
            self._tbl.setItem(i, 0, chk)
            values = (r.noms, r.grade, r.structure, r.position_admin, d.destination,
                      d.date_mise_route.strftime("%d/%m/%Y") if d.date_mise_route else "",
                      d.reference, d.observation, rid)
            for col, text in enumerate(values, start=1):
                text = str(text or "")
                cell = GradeSortTableWidgetItem(text, gh) if col == 2 else QTableWidgetItem(text)
                cell.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
                if col == COL_ID:
                    cell.setData(Qt.ItemDataRole.UserRole, rid)
                self._tbl.setItem(i, col, cell)
        self._tbl.blockSignals(False)
        self._tbl.setSortingEnabled(True)
        self._on_select()
        self._update_checked_label()

    def _on_item_changed(self, item: QTableWidgetItem) -> None:
        if item.column() != 0 or not item.data(Qt.ItemDataRole.UserRole):
            return
        rid = item.data(Qt.ItemDataRole.UserRole)
        if item.checkState() == Qt.CheckState.Checked:
            self._checked.add(rid)
        else:
            self._checked.discard(rid)
        self._update_checked_label()

    def _update_checked_label(self) -> None:
        from sme_gend.ui.check_all import sync_check_all

        sync_check_all(self._btn_select_all, (r.id for r in self._rows if r.id), self._checked)
        self._lbl_checked.setText(f"{len(self._checked)} coché(s) · {len(self._rows)} affiché(s)")
        self._btn_present.setEnabled(self._can_edit and bool(self._checked))

    def _toggle_select_all_visible(self) -> None:
        ids = {r.id for r in self._rows if r.id}
        if not ids:
            return
        self._checked = self._checked - ids if ids <= self._checked else self._checked | ids
        self._fill_table()

    def _current_row(self) -> ListeGeneraleRow | None:
        sel = self._tbl.selectionModel().selectedRows()
        if len(sel) != 1:
            return None
        item = self._tbl.item(sel[0].row(), COL_ID)
        rid = item.data(Qt.ItemDataRole.UserRole) if item else None
        return next((r for r in self._rows if r.id == rid), None)

    def _on_select(self) -> None:
        row = self._current_row()
        if row is None:
            n = len(self._tbl.selectionModel().selectedRows())
            self._lbl_agent.setText(f"{n} lignes sélectionnées" if n > 1 else "Aucune ligne sélectionnée")
            for label in (self._lbl_grade, self._lbl_structure):
                label.setText("—")
            self._f_destination.clear()
            self._f_date.set_empty()
            self._f_reference.clear()
            self._f_obs.clear()
            self._btn_save.setEnabled(False)
            return
        d = self._detail(row)
        self._lbl_agent.setText(row.noms or row.id or "—")
        self._lbl_grade.setText(self._ensure_grade_sort().display_label(row.grade) or "—")
        self._lbl_structure.setText(row.structure or "—")
        self._f_destination.setText(d.destination or "")
        if d.date_mise_route:
            self._f_date.set_from_text(d.date_mise_route.strftime("%d/%m/%Y"))
        else:
            self._f_date.set_empty()
        self._f_reference.setText(d.reference or "")
        self._f_obs.setPlainText(d.observation or "")
        self._btn_save.setEnabled(self._can_edit)

    # ----- écriture -----
    def _refresh_action_state(self) -> None:
        from sme_gend.services.auth_guard import session_can_edit_effectifs
        from sme_gend.services.sme_editing_policy import evaluate_editing_state

        state = evaluate_editing_state(self._settings, view_mois=self._view_mois)
        self._can_edit = session_can_edit_effectifs() and not state.locked and self._view_data.is_ready()
        self._lock_banner.setText(f"🔒 {state.detail}" if state.locked else "")
        self._lock_banner.setVisible(bool(state.locked))
        self._btn_save.setEnabled(self._can_edit and self._current_row() is not None)
        self._update_checked_label()

    def _check_can_edit(self) -> bool:
        if not self._view_data.is_ready():
            QMessageBox.information(self, "Instance de mise en route",
                                    "Attendez le chargement ou actualisez les données du mois sélectionné.")
            return False
        from sme_gend.services.auth_guard import require_permission
        from sme_gend.services.sme_editing_policy import evaluate_editing_state

        if not require_permission(self, "effectifs.edition", message="Permission refusée."):
            return False
        state = evaluate_editing_state(self._settings, view_mois=self._view_mois)
        if state.locked:
            QMessageBox.warning(self, "Instance de mise en route", state.detail)
            return False
        return True

    def _save_fiche(self) -> None:
        if not self._check_can_edit():
            return
        row = self._current_row()
        if row is None or not row.id:
            QMessageBox.information(self, "Instance de mise en route", "Sélectionnez une seule ligne.")
            return
        from sme_gend.ui.conge_edit_dialog import optional_date

        try:
            day = optional_date(self._f_date, "mise en route")
        except ValueError as exc:
            QMessageBox.warning(self, "Instance de mise en route", str(exc))
            return
        before = self._detail(row)
        after = MiseRouteDetail(self._f_destination.text().strip() or None, day,
                                self._f_reference.text().strip() or None,
                                self._f_obs.toPlainText().strip() or None)
        if after == before:
            QMessageBox.information(self, "Instance de mise en route", "Aucune modification à enregistrer.")
            return
        if not confirm_yes_no(self, "Enregistrer la fiche",
                              f"Enregistrer la fiche de mise en route de :\n{row.noms or row.id} ?",
                              default_no=True):
            return
        try:
            saved = self._sat.save_mise_en_route(row.id, after, expected=before)
        except Exception as exc:
            QMessageBox.critical(self, "Instance de mise en route", str(exc))
            return
        # Référence = fiche telle qu'enregistrée (normalisée par la base).
        self._details[str(row.id)] = saved if saved is not None else after
        selected = self._tbl.selectionModel().selectedRows()
        index = selected[0].row() if selected else None
        self._fill_table()
        if index is not None:
            self._tbl.selectRow(index)
        QMessageBox.information(self, "Instance de mise en route", "Fiche enregistrée.")

    def _reset_checked_to_present(self) -> None:
        if not self._check_can_edit():
            return
        targets = [r for r in self._rows_all if r.id in self._checked]
        if not targets:
            QMessageBox.information(self, "Remettre à Présent", "Cochez au moins une ligne.")
            return
        if not confirm_yes_no(
            self, "Remettre à Présent",
            f"Repasser {len(targets)} agent(s) en position « Présent » (arrivée à destination) ?\n\n"
            "La fiche de mise en route reste enregistrée pour ce mois.",
            default_no=True,
        ):
            return
        from sme_gend.services.liste_generale_cache import invalidate_liste_cache
        from sme_gend.services.padmin_satellite_apply import prepare_position_change
        from sme_gend.services.personnel_service import PersonnelService, _personnel_write

        try:
            current = {r.id: r for r in self._liste.fetch_all() if r.id}
        except Exception as exc:
            QMessageBox.critical(self, "Remettre à Présent", str(exc))
            return
        personnel = PersonnelService(self._scoped_settings)
        n_ok, errors = 0, []
        for target in targets:
            cur = current.get(target.id)
            if cur is None or not is_mise_route_row(cur):
                errors.append(f"{target.noms or target.id} : position modifiée entre-temps, ligne ignorée.")
                continue
            updated = replace(cur, position_admin="Présent")
            try:
                write = prepare_position_change(self, self._scoped_settings, updated,
                                                old_padmin=cur.position_admin, new_padmin="Présent")
                if write is False or write is None:
                    errors.append(f"{cur.noms or cur.id} : annulé.")
                    continue
                with _personnel_write(self._scoped_settings):
                    personnel.update_personnel(cur, updated, edit_motif="Fin d'instance de mise en route")
                    if callable(write):
                        write()
                n_ok += 1
            except Exception as exc:
                errors.append(f"{cur.noms or cur.id} : {exc}")
        invalidate_liste_cache(self._scoped_settings)
        self._checked.clear()
        self._view_data.mark_stale()
        self._reload_lists_async()
        msg = f"{n_ok} agent(s) remis à « Présent »."
        if errors:
            msg += "\n\nNon traités :\n" + "\n".join(errors[:8])
        QMessageBox.information(self, "Remettre à Présent", msg)

    def _on_export(self) -> None:
        from sme_gend.services.auth_guard import require_permission
        from sme_gend.ui.export_snapshot import visible_export_rows

        if not require_permission(self, "effectifs.export"):
            return
        try:
            rows = visible_export_rows(self._tbl, self._rows, key=lambda row: row.id)
        except ValueError as exc:
            QMessageBox.warning(self, "Export", str(exc))
            return
        if not rows:
            QMessageBox.information(self, "Export", "Aucune ligne à exporter.")
            return
        dest, _ = QFileDialog.getSaveFileName(
            self, "Exporter les mises en route", str(Path.home() / "Mise_en_route.xlsx"), "Excel (*.xlsx)",
        )
        if not dest or not confirm_overwrite_file(self, dest):
            return
        try:
            export_mise_route_workbook(Path(dest), rows=rows, settings=self._scoped_settings,
                                       details={str(r.id): self._detail(r) for r in rows})
        except Exception as exc:
            QMessageBox.critical(self, "Export", str(exc))
            return
        QMessageBox.information(self, "Export", f"Fichier enregistré :\n{dest}")
