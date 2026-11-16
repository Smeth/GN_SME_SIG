"""Fenêtre modale : subdivisions d'arme (SubArme) liées à une structure dans ListeGenerale."""

from __future__ import annotations

from sme_gend.ui.reference_task import run_reference_task

from sme_gend.repositories.reference_write_guard import ReferenceConflictError
from sme_gend.ui.reference_conflict import show_reference_conflict

from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QComboBox,
    QInputDialog,
    QAbstractItemView,
    QListWidget,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from sme_gend.models.structure import StructureRow
from sme_gend.services.referentiel_service import ReferentielService
from sme_gend.ui.confirm_dialogs import confirm_yes_no
from sme_gend.services.structure_organigram_service import StructureOrganigramService
from sme_gend.ui.responsive_panels import WrapLayout


class StructureSubdivisionsDialog(QDialog):
    """Liste des SubArme distincts pour une structure + édition intégrée de la structure."""

    def __init__(
        self,
        parent,
        service: ReferentielService,
        structure: StructureRow,
        *,
        on_structure_changed: Callable[[], None] | None = None,
        allow_edit: bool = True,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Subdivisions — {structure.code}")
        self.setModal(True)
        self.setMinimumWidth(420)
        self.setObjectName("StructureSubdivisionsDialog")

        self._service = service
        self._structure = structure
        self._on_structure_changed = on_structure_changed
        self._allow_edit = allow_edit
        self._org = StructureOrganigramService(service.settings)
        self._snapshot = None
        self._node = None
        # Régions : rattachement brigade → compagnie (même enregistrement que Liste des présents > Organiser…).
        self._is_region = (structure.code or "").upper().startswith("RG-")
        self._org_snapshot = None

        title = QLabel(structure.designation or structure.code)
        title.setObjectName("modalTitle")
        title.setWordWrap(True)
        tf = QFont()
        tf.setPointSize(13)
        tf.setWeight(QFont.Weight.DemiBold)
        title.setFont(tf)

        sub = QLabel(
            f"Code structure : <b>{structure.code}</b><br/>"
            "Rattachements officiels et libellés observés dans les dossiers du mois consulté. "
            "La nomenclature U→D→T classe les unités ; les rattachements RSA les associent à cette structure. "
            "Une modification de nomenclature ne réécrit pas les dossiers historiques."
        )
        sub.setWordWrap(True)
        sub.setTextFormat(Qt.TextFormat.RichText)
        sub.setObjectName("modalSubtitle")

        self._list = QListWidget()
        self._list.setAlternatingRowColors(True)
        self._list.setMinimumHeight(200)
        # Plusieurs brigades peuvent être rattachées d'un coup à la même compagnie.
        self._list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)

        self._btn_refresh = QPushButton("Actualiser la liste")
        self._btn_refresh.clicked.connect(lambda: self._reload_list(silent=False))

        btn_row = WrapLayout()
        btn_row.addWidget(self._btn_refresh)
        self._btn_add_sub = QPushButton("Nouvelle subdivision…")
        self._btn_add_sub.setToolTip("Ajoute une subdivision à cette structure : il suffit de saisir son nom.")
        self._btn_rename_sub = QPushButton("Renommer…")
        self._btn_delete_sub = QPushButton("Supprimer le rattachement…")
        for button, action in ((self._btn_add_sub,'create'),(self._btn_rename_sub,'rename'),(self._btn_delete_sub,'delete')):
            button.clicked.connect(lambda checked=False,a=action:self._change_subdivision(a))
            button.setEnabled(allow_edit)
            btn_row.addWidget(button)
        self._list.currentItemChanged.connect(self._sync_subdivision_actions)
        self._list.itemSelectionChanged.connect(self._sync_subdivision_actions)

        self._g_company = QGroupBox("Compagnies et brigades")
        self._g_company.setObjectName("settingsPathsGroup")
        self._g_company.setVisible(self._is_region)
        self._company_hint = QLabel(
            "Sélectionnez une ou plusieurs brigades (Ctrl ou Maj + clic), puis choisissez leur compagnie. "
            "La liste des présents et ses exports placent ensuite les brigades sous leur compagnie. "
            "Même enregistrement que Liste des présents > Organiser…"
        )
        self._company_hint.setWordWrap(True)
        self._company_hint.setObjectName("settingsPathsHint")
        self._btn_attach_company = QPushButton("Rattacher à une compagnie…")
        self._btn_attach_company.clicked.connect(self._attach_to_company)
        self._btn_detach_company = QPushButton("Retirer de la compagnie")
        self._btn_detach_company.clicked.connect(self._detach_from_company)
        company_row = QHBoxLayout()
        company_row.addWidget(self._btn_attach_company)
        company_row.addWidget(self._btn_detach_company)
        company_row.addStretch()
        company_lay = QVBoxLayout(self._g_company)
        company_lay.addWidget(self._company_hint)
        company_lay.addLayout(company_row)

        # Édition intégrée (au lieu d'une modale imbriquée) : le code n'est pas
        # modifiable une fois la structure créée, seuls désignation et ordre le sont.
        self._g_edit = QGroupBox("Modifier la structure")
        self._g_edit.setObjectName("settingsPathsGroup")
        self._g_edit.setVisible(allow_edit)
        edit_form = QFormLayout()
        self._edit_designation = QLineEdit(structure.designation)
        self._edit_ordre = QLineEdit(
            "" if structure.ordre_tri is None else str(structure.ordre_tri)
        )
        self._edit_ordre.setPlaceholderText("Vide = aucun")
        edit_form.addRow("Désignation *", self._edit_designation)
        edit_form.addRow("Ordre tri", self._edit_ordre)
        self._btn_save_struct = QPushButton("Enregistrer les modifications")
        self._btn_save_struct.setObjectName("primaryButton")
        self._btn_save_struct.clicked.connect(self._save_structure_changes)
        self._btn_type = QPushButton("Type d'unité…")
        self._btn_type.clicked.connect(self._edit_type_unite)
        edit_lay = QVBoxLayout(self._g_edit)
        edit_lay.addLayout(edit_form)
        type_row = QHBoxLayout()
        type_row.addWidget(self._btn_save_struct)
        type_row.addWidget(self._btn_type)
        type_row.addStretch()
        edit_lay.addLayout(type_row)

        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        bb.rejected.connect(self.reject)
        close_btn = bb.button(QDialogButtonBox.StandardButton.Close)
        if close_btn:
            close_btn.setText("Fermer")

        lay = QVBoxLayout(self)
        lay.addWidget(title)
        lay.addWidget(sub)
        lay.addLayout(btn_row)
        lay.addWidget(self._list, stretch=1)
        lay.addWidget(self._g_company)
        lay.addWidget(self._g_edit)
        lay.addWidget(bb)

        self._reload_list(silent=True)

    def _reload_list(self, *, silent: bool = False) -> None:
        if not silent:
            if not confirm_yes_no(
                self,
                "Actualiser",
                "Recharger la liste des subdivisions depuis MySQL ?",
                default_no=False,
            ):
                return
        self._snapshot = None
        self._sync_subdivision_actions()
        try:
            snapshot = run_reference_task(self,"Référentiel",lambda: self._org.subdivision_editor_snapshot())
            tree = run_reference_task(self,"Référentiel",lambda: self._org.fetch_tree())
            node = next((n for n in tree if n.code==self._structure.code),None)
            if node is None:
                raise ValueError("Structure introuvable. Actualisez le module.")
        except Exception as e:
            self._list.clear()
            self._list.addItem("Lecture impossible. Actualisez avant toute modification.")
            QMessageBox.critical(self, "Subdivisions", str(e))
            return
        self._snapshot, self._node = snapshot, node
        self._org_snapshot = self._load_organization() if self._is_region else None
        self._list.clear()
        self._sync_subdivision_actions()
        if not node.subdivisions:
            self._list.addItem("(Aucune subdivision d'arme enregistrée pour cette structure)")
            i = self._list.item(0)
            if i:
                i.setFlags(Qt.ItemFlag.NoItemFlags)
            return
        for s in node.subdivisions:
            origin = "Rattachée au référentiel" if s.from_referentiel else "Donnée seule — à rattacher"
            text = f"{s.libelle} — {origin} · {s.agent_count} fiche(s) du mois"
            company_text, tooltip = self._company_text(s.rsa_id)
            self._list.addItem(text + company_text)
            item = self._list.item(self._list.count()-1)
            item.setData(Qt.ItemDataRole.UserRole,s)
            if tooltip:
                item.setToolTip(tooltip)
        self._sync_subdivision_actions()

    def _sync_subdivision_actions(self, *args):
        ready=self._allow_edit and self._snapshot is not None and self._org.settings==self._service.settings
        item=self._list.currentItem()
        selected=item.data(Qt.ItemDataRole.UserRole) if item else None
        self._btn_add_sub.setEnabled(ready)
        self._btn_rename_sub.setEnabled(ready and selected is not None and selected.rsa_id is not None)
        self._btn_delete_sub.setEnabled(ready and selected is not None and selected.rsa_id is not None)
        brigades = self._selected_brigade_ids() if self._org_snapshot is not None else []
        units = self._org_snapshot.draft.units if self._org_snapshot is not None else {}
        self._btn_attach_company.setEnabled(ready and bool(brigades) and bool(self._companies()))
        self._btn_detach_company.setEnabled(ready and any(units[uid].parent is not None for uid in brigades))

    # --- Compagnies et brigades (régions) ---------------------------------------------
    def _load_organization(self):
        from sme_gend.services.presents_organization import PresentsOrganizationService
        try:
            snapshot = run_reference_task(self, "Organisation",
                                          lambda: PresentsOrganizationService(self._service.settings).load())
        except Exception as exc:
            self._company_hint.setText(f"Rattachements indisponibles : {exc}")
            return None
        return snapshot

    def _structure_id(self):
        draft = self._org_snapshot.draft
        return next((sid for sid, pair in draft.structures.items() if pair[0] == self._structure.code), None)

    def _companies(self):
        from sme_gend.services.liste_present_rg_template import is_rg_compagnie
        if self._org_snapshot is None:
            return []
        sid = self._structure_id()
        draft = self._org_snapshot.draft
        return [unit for uid in draft.order for unit in [draft.units[uid]]
                if unit.structure_id == sid and unit.parent is None and is_rg_compagnie(unit.label)]

    def _is_brigade(self, uid) -> bool:
        unit = self._org_snapshot.draft.units.get(uid) if self._org_snapshot is not None else None
        from sme_gend.services.liste_present_rg_template import is_company_member
        return unit is not None and is_company_member(unit.label)

    def _selected_brigade_ids(self) -> list[int]:
        ids = []
        for item in self._list.selectedItems():
            sub = item.data(Qt.ItemDataRole.UserRole)
            rsa = getattr(sub, "rsa_id", None)
            if rsa is not None and self._is_brigade(rsa):
                ids.append(rsa)
        return ids

    def _company_text(self, rsa_id) -> tuple[str, str]:
        """Suffixe affiché : compagnie d'une brigade, ou nombre de brigades d'une compagnie."""
        from sme_gend.services.liste_present_rg_template import is_rg_compagnie
        if self._org_snapshot is None or rsa_id is None:
            return "", ""
        units = self._org_snapshot.draft.units
        unit = units.get(rsa_id)
        if unit is None:
            return "", ""
        if self._is_brigade(rsa_id):
            if unit.parent is None:
                return " · Compagnie : non rattachée", ""
            return f" · Compagnie : {units[unit.parent].label}", ""
        if is_rg_compagnie(unit.label):
            children = [u.label for u in units.values() if u.parent == rsa_id]
            return f" · {len(children)} brigade(s) rattachée(s)", "\n".join(children)
        return "", ""

    def _attach_to_company(self) -> None:
        brigades = self._selected_brigade_ids()
        companies = self._companies()
        if not brigades or not companies:
            QMessageBox.information(self, "Compagnie", "Sélectionnez au moins une brigade de cette région.")
            return
        labels = [c.label for c in companies]
        choice, ok = QInputDialog.getItem(self, "Rattacher à une compagnie",
                                          f"Compagnie pour {len(brigades)} brigade(s) :", labels, 0, False)
        if not ok:
            return
        company = companies[labels.index(choice)]
        self._save_company_links(brigades, ("unit", company.id))

    def _detach_from_company(self) -> None:
        units = self._org_snapshot.draft.units if self._org_snapshot is not None else {}
        brigades = [uid for uid in self._selected_brigade_ids() if units[uid].parent is not None]
        if not brigades:
            QMessageBox.information(self, "Compagnie", "Sélectionnez une brigade rattachée à une compagnie.")
            return
        self._save_company_links(brigades, ("structure", self._structure_id()))

    def _save_company_links(self, brigades: list[int], target) -> None:
        from copy import deepcopy

        from sme_gend.services.presents_organization import PresentsOrganizationService
        from sme_gend.services.sme_editing_policy import evaluate_editing_state
        if self._org_snapshot is None or self._org.settings != self._service.settings:
            QMessageBox.warning(self, "Compagnie", "Rechargez les données avant cette action.")
            return
        if evaluate_editing_state(self._service.settings).locked:
            QMessageBox.warning(self, "Compagnie", "Édition verrouillée pour cette période.")
            return
        draft = deepcopy(self._org_snapshot.draft)
        try:
            for uid in brigades:
                draft.move(("unit", uid), target, "on", "attach")
            draft.validate(self._org_snapshot.draft)
        except ValueError as exc:
            QMessageBox.warning(self, "Compagnie", str(exc))
            return
        lines = draft.summary(self._org_snapshot.draft)
        changes = [line for line in lines if "→" in line]
        if not changes:
            QMessageBox.information(self, "Compagnie", "Aucun changement : ces brigades sont déjà à cette place.")
            return
        if not confirm_yes_no(self, "Confirmer les rattachements",
                              "\n".join(changes) + "\n\nLa liste des présents suivra cette organisation.",
                              default_no=True):
            return
        snapshot = self._org_snapshot
        try:
            run_reference_task(self, "Organisation",
                               lambda: PresentsOrganizationService(self._service.settings).save(snapshot, draft))
        except ReferenceConflictError as exc:
            show_reference_conflict(self, exc)
            self._reload_list(silent=True)
            return
        except Exception as exc:
            QMessageBox.warning(self, "Compagnie", str(exc))
            return
        self._reload_list(silent=True)
        if self._on_structure_changed:
            self._on_structure_changed()

    def _change_subdivision(self, action):
        from sme_gend.services.sme_editing_policy import evaluate_editing_state
        if not self._allow_edit or self._snapshot is None or self._org.settings!=self._service.settings:
            QMessageBox.warning(self,"Subdivisions","Rechargez les données avant cette action.")
            return
        if evaluate_editing_state(self._service.settings).locked:
            QMessageBox.warning(self,"Subdivisions","Édition verrouillée pour cette période.")
            return
        item=self._list.currentItem()
        selected=item.data(Qt.ItemDataRole.UserRole) if item else None
        if action!='create' and (selected is None or selected.rsa_id is None):
            QMessageBox.information(self,"Subdivisions","Sélectionnez une subdivision rattachée. Pour une subdivision présente seulement dans les fiches, utilisez « Nouvelle subdivision… ».")
            return
        label=selected.libelle if selected else ''
        leaf_id=None
        hierarchy_path=None
        if action=='create':
            from sme_gend.ui.subdivision_create_dialog import SubdivisionCreateDialog
            # Préremplissage seulement pour une subdivision présente dans les fiches mais
            # pas encore rattachée ; sinon le nom part vide.
            prefill = label if selected is not None and selected.rsa_id is None else ''
            dialog = SubdivisionCreateDialog(self._snapshot, self, label=prefill)
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return
            hierarchy_path, label = dialog.values()
        if action=='rename':
            label,ok=QInputDialog.getText(self,"Subdivision","Libellé dans cette structure :",text=label)
            if not ok or not label.strip():return
        scope=("Référentiel global et libellés des dossiers du mois consulté uniquement ; les autres périodes ne sont pas réécrites."
               if action=='rename' else "La suppression est refusée si une situation ou affectation utilise ce rattachement, même historique."
               if action=='delete' else "Création du rattachement officiel et association des dossiers correspondants du mois consulté.")
        if not confirm_yes_no(self,"Confirmer la portée",f"{self._structure.code} — {label}\n{scope}",default_no=True):return
        try:
            run_reference_task(self,"Référentiel",lambda: self._org.change_subdivision(action,self._node.structure_id,self._structure.code,label=label,
                rsa_id=selected.rsa_id if selected and action!='create' else None,leaf_id=leaf_id,expected=self._snapshot,
                hierarchy_path=hierarchy_path))
        except Exception as exc:
            QMessageBox.warning(self,"Subdivisions",str(exc))
            return
        self._reload_list(silent=True)
        if self._on_structure_changed:self._on_structure_changed()

    def _save_structure_changes(self) -> None:
        if not self._allow_edit:
            return
        designation = self._edit_designation.text().strip()
        if not designation:
            QMessageBox.warning(self, "Structure", "La désignation est obligatoire.")
            return
        ordre_txt = self._edit_ordre.text().strip()
        ordre: int | None = None
        if ordre_txt:
            try:
                ordre = int(ordre_txt)
            except ValueError:
                QMessageBox.warning(self, "Structure", "Ordre de tri : nombre entier attendu.")
                return
        code = self._structure.code
        if not confirm_yes_no(
            self,
            "Confirmer",
            f"Enregistrer les modifications de la structure « {code} » dans ref_structure (MySQL) ?",
            default_no=True,
        ):
            return
        try:
            run_reference_task(self,"Référentiel",lambda: self._service.structure_update(
                code,
                designation,
                ordre,
                famille_unite=self._structure.famille_unite,
                expected=self._structure,
            ))
        except ReferenceConflictError as exc:
            show_reference_conflict(self, exc)
            return
        except Exception as e:
            QMessageBox.critical(self, "Enregistrement", str(e))
            return
        fresh = run_reference_task(self,"Référentiel",lambda: self._service.structures())
        self._structure = next((s for s in fresh if s.code == code), self._structure)
        self._edit_designation.setText(self._structure.designation)
        self._edit_ordre.setText(
            "" if self._structure.ordre_tri is None else str(self._structure.ordre_tri)
        )
        if self._on_structure_changed is not None:
            self._on_structure_changed()

    def _edit_type_unite(self) -> None:
        if not self._allow_edit:
            return
        from sme_gend.ui.structure_edit_dialog import StructureEditDialog

        dlg = StructureEditDialog(self, self._structure)
        while dlg.exec() == QDialog.DialogCode.Accepted:
            code, designation, ordre, famille = dlg.values()
            if not designation:
                QMessageBox.warning(self, "Structure", "La désignation est obligatoire.")
                return
            if not confirm_yes_no(
                self,
                "Confirmer",
                f"Enregistrer le type d'unité pour « {code} » ?",
                default_no=False,
            ):
                return
            try:
                run_reference_task(self,"Référentiel",lambda: self._service.structure_update(
                    code, designation, ordre, famille_unite=famille, expected=self._structure
                ))
            except ReferenceConflictError as exc:
                show_reference_conflict(self, exc, draft=True)
                continue
            except Exception as e:
                QMessageBox.critical(self, "Enregistrement", str(e))
                return
            self._structure = next((row for row in run_reference_task(self,"Référentiel",lambda: self._service.structures()) if row.code==code), self._structure)
            self._edit_designation.setText(self._structure.designation)
            self._edit_ordre.setText("" if self._structure.ordre_tri is None else str(self._structure.ordre_tri))
            if self._on_structure_changed is not None:
                self._on_structure_changed()
            return
