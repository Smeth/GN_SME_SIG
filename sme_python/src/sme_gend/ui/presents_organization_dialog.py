"""Tree editor for deliberate, previewed organization changes."""
from copy import deepcopy

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QHBoxLayout, QLabel, QLineEdit,
    QMessageBox, QPlainTextEdit, QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout,
)

from sme_gend.services.liste_present_rg_template import is_company_member

from sme_gend.services.search_text import normalize_search_text
from sme_gend.ui.confirm_dialogs import confirm_yes_no


class OrganizationTree(QTreeWidget):
    def __init__(self, on_move, parent=None):
        super().__init__(parent)
        self.on_move = on_move
        self.setObjectName('organizationTree')
        self.setHeaderLabels(['Structure / compagnie / brigade', 'Type'])
        self.setColumnWidth(0, 680)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.setDropIndicatorShown(True)
        self.setDragDropOverwriteMode(False)
        self.setAlternatingRowColors(True)

    def dropEvent(self, event):
        source, target = self.currentItem(), self.itemAt(event.position().toPoint())
        if event.source() is not self or source is None or target is None:
            event.ignore()
            return
        positions = {QAbstractItemView.DropIndicatorPosition.AboveItem: 'before',
                     QAbstractItemView.DropIndicatorPosition.BelowItem: 'after',
                     QAbstractItemView.DropIndicatorPosition.OnItem: 'on'}
        position = positions.get(self.dropIndicatorPosition())
        if position and self.on_move(source.data(0, Qt.ItemDataRole.UserRole),
                                     target.data(0, Qt.ItemDataRole.UserRole), position):
            event.acceptProposedAction()
        else:
            event.ignore()


class PresentsOrganizationDialog(QDialog):
    def __init__(self, service, snapshot, parent=None):
        super().__init__(parent)
        self.service, self.snapshot = service, snapshot
        self.draft = deepcopy(snapshot.draft)
        self.setWindowTitle('Organiser les structures, compagnies et brigades')
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint, True)
        self.resize(1100, 780)
        self.setMinimumSize(760, 560)
        layout = QVBoxLayout(self)
        title = QLabel(f'<b>Organisation — mois consulté : {snapshot.month}</b>')
        layout.addWidget(title)
        note = QLabel('Les rattachements du référentiel sont partagés entre postes. '
                      'Un changement de structure actualise les dossiers du mois consulté uniquement. '
                      'Aucun changement n’est enregistré avant votre clic sur Enregistrer.')
        note.setWordWrap(True)
        layout.addWidget(note)
        bar = QHBoxLayout()
        self.mode = QComboBox()
        self.mode.setObjectName('organizationMode')
        self.mode.addItem('Ordre : déposer entre deux lignes du même niveau', 'order')
        self.mode.addItem('Rattachements : déposer sur une structure ou une compagnie', 'attach')
        bar.addWidget(self.mode, 2)
        self.search = QLineEdit()
        self.search.setPlaceholderText('Rechercher une unité…')
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter)
        bar.addWidget(self.search, 1)
        layout.addLayout(bar)
        hint = QLabel('Région → compagnie → brigades. Les brigades sans compagnie restent directement sous la région. '
                      'En mode Rattachements, déposer une brigade sur la région retire son lien à la compagnie.')
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.tree = OrganizationTree(self._move, self)
        layout.addWidget(self.tree, 1)
        controls = QHBoxLayout()
        for title, action in [('↑ Monter', lambda: self._step(-1)), ('↓ Descendre', lambda: self._step(1)),
                              ('Rattacher à…', self._attach), ('Tout déplier', self.tree.expandAll),
                              ('Tout replier', self.tree.collapseAll)]:
            button = QPushButton(title)
            button.setAutoDefault(False)
            button.clicked.connect(action)
            controls.addWidget(button)
        layout.addLayout(controls)
        self.status = QLabel()
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.preview = QPlainTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setMaximumHeight(125)
        self.preview.setPlaceholderText('Les changements à enregistrer apparaîtront ici.')
        layout.addWidget(self.preview)
        buttons = QHBoxLayout()
        reset = QPushButton('Annuler les changements')
        reset.setAutoDefault(False)
        reset.clicked.connect(self._reset)
        buttons.addWidget(reset)
        buttons.addStretch()
        close = QPushButton('Fermer')
        close.setAutoDefault(False)
        close.clicked.connect(self.reject)
        buttons.addWidget(close)
        self.save_button = QPushButton('Enregistrer les changements')
        self.save_button.setObjectName('organizationSave')
        self.save_button.setDefault(True)
        self.save_button.clicked.connect(self._save)
        buttons.addWidget(self.save_button)
        layout.addLayout(buttons)
        self._render()

    def _render(self, selected=None):
        expanded = {key for key, item in getattr(self, 'items', {}).items() if item.isExpanded()}
        self.tree.clear()
        self.items = {}
        def item_for(key, label, kind, parent=None):
            item = QTreeWidgetItem([label, kind])
            item.setData(0, Qt.ItemDataRole.UserRole, key)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsDragEnabled | Qt.ItemFlag.ItemIsDropEnabled)
            (parent.addChild(item) if parent else self.tree.addTopLevelItem(item))
            self.items[key] = item
            item.setExpanded(key in expanded)
            return item
        for sid in self.draft.structure_order:
            code, label = self.draft.structures[sid]
            root = item_for(('structure', sid), f'{code} — {label}', 'Région' if code.startswith('RG-') else 'Structure')
            for uid in self.draft.order:
                unit = self.draft.units[uid]
                if unit.structure_id != sid or unit.parent is not None:
                    continue
                children = [child for child in self.draft.order if self.draft.units[child].parent == uid]
                from sme_gend.services.liste_present_rg_template import is_rg_compagnie
                kind = 'Compagnie' if code.startswith('RG-') and is_rg_compagnie(unit.label) else (
                    'Brigade sans compagnie' if is_company_member(unit.label) else 'Subdivision')
                node = item_for(('unit', uid), unit.label, kind, root)
                for child in children:
                    item_for(('unit', child), self.draft.units[child].label, 'Brigade', node)
        if selected in self.items:
            item = self.items[selected]
            ancestor = item.parent()
            while ancestor:
                ancestor.setExpanded(True)
                ancestor = ancestor.parent()
            self.tree.setCurrentItem(item)
            self.tree.scrollToItem(item)
        changes = self.draft.summary(self.snapshot.draft)
        self.preview.setPlainText('\n'.join(changes))
        self.save_button.setEnabled(bool(changes))
        self._filter(self.search.text())

    def _filter(self, text):
        needle = normalize_search_text(text)
        def visit(item, inherited=False):
            own = inherited or not needle or needle in normalize_search_text(item.text(0))
            child_matches = [visit(item.child(i), own) for i in range(item.childCount())]
            visible = own or any(child_matches)
            item.setHidden(not visible)
            if needle and any(child_matches):
                item.setExpanded(True)
            return visible
        for i in range(self.tree.topLevelItemCount()):
            visit(self.tree.topLevelItem(i))
        self.tree.setDragEnabled(not bool(needle))
        self.tree.setAcceptDrops(not bool(needle))
        self.status.setText('Recherche active : effacez-la pour réorganiser les lignes.' if needle else
                            ('Brouillon — changements non enregistrés.' if self.draft != self.snapshot.draft else
                             'Choisissez un mode, puis déplacez une ligne.'))

    def _move(self, source, target, position, mode=None):
        if self.search.text().strip():
            self.status.setText('Effacez la recherche avant de déplacer une unité.')
            return False
        candidate = deepcopy(self.draft)
        try:
            candidate.move(source, target, position, mode or self.mode.currentData())
            candidate.validate(self.snapshot.draft)
        except (ValueError, KeyError) as exc:
            self.status.setText(str(exc))
            return False
        self.draft = candidate
        self._render(source)
        return True

    def _step(self, direction):
        item = self.tree.currentItem()
        if item is None:
            return
        key = item.data(0, Qt.ItemDataRole.UserRole)
        siblings = self.draft.siblings(key)
        index = siblings.index(key) + direction
        if 0 <= index < len(siblings):
            self._move(key, siblings[index], 'before' if direction < 0 else 'after', 'order')

    def _attach(self):
        from PySide6.QtWidgets import QInputDialog
        item = self.tree.currentItem()
        if item is None or item.data(0, Qt.ItemDataRole.UserRole)[0] != 'unit':
            self.status.setText('Sélectionnez une subdivision ou une brigade.')
            return
        key = item.data(0, Qt.ItemDataRole.UserRole)
        from sme_gend.services.liste_present_rg_template import is_rg_compagnie
        choices = [(f'Structure : {self.draft.structures[sid][0]}', ('structure', sid)) for sid in self.draft.structure_order]
        choices += [(f'Compagnie : {self.draft.structures[u.structure_id][0]} / {u.label}', ('unit', uid))
                    for uid, u in self.draft.units.items() if is_rg_compagnie(u.label) and uid != key[1]
                    and self.draft.structures[u.structure_id][0].startswith('RG-')]
        labels = [label for label, _ in choices]
        label, ok = QInputDialog.getItem(self, 'Choisir le rattachement', 'Déplacer sous :', labels, 0, False)
        if ok:
            self._move(key, choices[labels.index(label)][1], 'on', 'attach')

    def _reset(self):
        if self.draft != self.snapshot.draft and confirm_yes_no(self, 'Annuler le brouillon',
            'Abandonner les changements non enregistrés ?', default_no=True):
            self.draft = deepcopy(self.snapshot.draft)
            self._render()

    def _save(self):
        from sme_gend.ui.bg_task import run_with_progress
        try:
            result = run_with_progress(self, 'Enregistrer l’organisation', 'Vérification et enregistrement…',
                                       lambda: self.service.save(self.snapshot, deepcopy(self.draft)))
        except Exception as exc:
            QMessageBox.warning(self, 'Organisation non enregistrée', str(exc) + '\nLe brouillon est conservé.')
            return
        if result:
            self.snapshot.draft = deepcopy(self.draft)
            self.accept()

    def reject(self):
        if self.draft != self.snapshot.draft and not confirm_yes_no(self, 'Brouillon non enregistré',
            'Fermer et abandonner les changements ?', default_no=True):
            return
        super().reject()
