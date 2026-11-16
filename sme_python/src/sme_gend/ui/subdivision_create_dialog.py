"""Nouvelle subdivision : le nom suffit ; la nomenclature nationale U/D/T reste en option avancée."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QCompleter, QDialog, QDialogButtonBox, QFormLayout,
    QGroupBox, QLabel, QLineEdit, QMessageBox, QVBoxLayout, QWidget)
from sme_gend.repositories.hierarchy_merge_guard import hierarchy_rows
from sme_gend.services.subdivision_creation import validate_creation_path
from sme_gend.services.subdivision_simple import (find_existing_leaf, organisational_names,
    simple_creation_path)

_LEVEL_TITLES = ('Ensemble (niveau U)', 'Organisme (niveau D)', 'Subdivision (niveau T)')


class SubdivisionCreateDialog(QDialog):
    def __init__(self, snapshot, parent=None, *, label=''):
        super().__init__(parent)
        self.setWindowTitle('Nouvelle subdivision')
        self.resize(560, 260)
        self._snapshot = snapshot
        self._nodes, self._levels = hierarchy_rows(snapshot)
        self._levels_ui = []
        root = QVBoxLayout(self)

        hint = QLabel('Saisissez le nom de la subdivision (secrétariat, division, brigade…). '
                      'Si elle existe déjà dans une autre structure, choisissez-la dans la liste proposée.')
        hint.setWordWrap(True)
        root.addWidget(hint)
        self._name = QLineEdit(label)
        self._name.setMaxLength(512)
        self._name.setPlaceholderText('Ex. : SECRÉTARIAT')
        completer = QCompleter(organisational_names(snapshot), self)
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        completer.setFilterMode(Qt.MatchFlag.MatchContains)
        self._name.setCompleter(completer)
        self._name.textChanged.connect(self._refresh_status)
        name_form = QFormLayout()
        name_form.addRow('Nom *', self._name)
        root.addLayout(name_form)
        self._status = QLabel()
        self._status.setWordWrap(True)
        self._status.setObjectName('mutedHint')
        root.addWidget(self._status)

        self._advanced = QCheckBox('Rattacher à la nomenclature nationale (avancé)')
        self._advanced.setToolTip('Pour un organisme de la liste nationale Access (Présidence, Gouvernement, '
                                  'Force publique…). Inutile pour une subdivision interne.')
        self._advanced.toggled.connect(self._toggle_advanced)
        root.addWidget(self._advanced)
        self._advanced_box = QWidget()
        box = QVBoxLayout(self._advanced_box)
        box.setContentsMargins(0, 0, 0, 0)
        for index, title in enumerate(_LEVEL_TITLES):
            group = QGroupBox(title)
            form = QFormLayout(group)
            combo, code, text = QComboBox(), QLineEdit(), QLineEdit()
            code.setMaxLength(64)
            text.setMaxLength(512)
            code.setPlaceholderText('Code du nouveau niveau')
            text.setPlaceholderText('Libellé du nouveau niveau')
            form.addRow('Niveau *', combo)
            form.addRow('Code *', code)
            form.addRow('Libellé *', text)
            self._levels_ui.append((combo, code, text, form))
            combo.currentIndexChanged.connect(lambda _i, level=index: self._changed(level))
            box.addWidget(group)
        self._advanced_box.setVisible(False)
        root.addWidget(self._advanced_box)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Save).setText('Ajouter à la structure')
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText('Annuler')
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addStretch()
        root.addWidget(buttons)
        self._populate(0)
        self._refresh_status()

    # --- mode simple -------------------------------------------------------------
    def _refresh_status(self, *_args):
        name = self._name.text().strip()
        if self._advanced.isChecked():
            self._status.setText('Le nom ci-dessus est le libellé affiché dans la structure '
                                 '(vide : libellé du niveau « Subdivision »).')
        elif not name:
            self._status.setText('')
        elif find_existing_leaf(self._snapshot, name) is not None:
            self._status.setText('✓ Cette subdivision existe déjà : elle sera ajoutée à la structure.')
        else:
            self._status.setText('Nouvelle subdivision : elle sera créée puis ajoutée à la structure.')

    def _toggle_advanced(self, checked):
        self._advanced_box.setVisible(checked)
        self._refresh_status()
        self.adjustSize()

    # --- mode avancé (nomenclature U/D/T) ------------------------------------------
    def _populate(self, index):
        combo, code, text, form = self._levels_ui[index]
        parent = 1 if index == 0 else self._levels_ui[index - 1][0].currentData()
        combo.blockSignals(True)
        combo.clear()
        choices = sorted((row for row in self._nodes.values()
                          if parent is not None and row[1] == parent and self._levels[row[0]] == index + 1),
                         key=lambda row: (str(row[2]), str(row[3])))
        if choices:
            combo.addItem('— Choisir —', -1)
        for row in choices:
            combo.addItem(f'{row[3]}  ({row[2]})', row[0])
        combo.addItem('+ Créer ce niveau…', None)
        combo.blockSignals(False)
        self._changed(index)

    def _changed(self, index):
        combo, code, text, form = self._levels_ui[index]
        new = combo.currentData() is None
        form.setRowVisible(code, new)
        form.setRowVisible(text, new)
        if index < 2:
            self._populate(index + 1)

    def values(self):
        if not self._advanced.isChecked():
            return simple_creation_path(self._snapshot, self._name.text())
        path = [combo.currentData() if combo.currentData() is not None
                else dict(code=code.text(), libelle=text.text())
                for combo, code, text, _ in self._levels_ui]
        path = validate_creation_path(self._snapshot, path)
        leaf = path[-1]
        label = self._name.text().strip() or (self._nodes[leaf][3] if isinstance(leaf, int) else leaf['libelle'])
        if not label:
            raise ValueError('Le libellé de la subdivision est obligatoire.')
        return path, str(label).strip()

    def accept(self):
        try:
            self.values()
        except ValueError as exc:
            QMessageBox.warning(self, 'Subdivision', str(exc))
            return
        super().accept()
