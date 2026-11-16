"""Petite fenêtre « nom seul », avec proposition des noms existants pendant la frappe."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCompleter, QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit, QMessageBox, QVBoxLayout,
)


class SimpleNameDialog(QDialog):
    def __init__(self, parent, title: str, hint: str, *, placeholder: str = "",
                 suggestions: list[str] | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(480)
        self._existing = {(x or "").strip().casefold(): x for x in suggestions or [] if (x or "").strip()}
        label = QLabel(hint)
        label.setWordWrap(True)
        self._name = QLineEdit()
        self._name.setMaxLength(255)
        self._name.setPlaceholderText(placeholder)
        if self._existing:
            completer = QCompleter(sorted(self._existing.values(), key=str.casefold), self)
            completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
            completer.setFilterMode(Qt.MatchFlag.MatchContains)
            self._name.setCompleter(completer)
        self._status = QLabel()
        self._status.setObjectName("mutedHint")
        self._status.setWordWrap(True)
        self._name.textChanged.connect(self._refresh)
        form = QFormLayout()
        form.addRow("Nom *", self._name)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Créer et relier")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Annuler")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addWidget(label)
        lay.addLayout(form)
        lay.addWidget(self._status)
        lay.addWidget(buttons)

    def _refresh(self, *_args) -> None:
        name = self.value()
        if not name:
            self._status.setText("")
        elif name.casefold() in self._existing:
            self._status.setText("✓ Existe déjà : elle sera simplement reliée.")
        else:
            self._status.setText("Nouvelle : elle sera créée puis reliée.")

    def value(self) -> str:
        return " ".join(self._name.text().split())

    def accept(self) -> None:
        if not self.value():
            QMessageBox.warning(self, self.windowTitle(), "Saisissez un nom.")
            return
        super().accept()


def ask_new_name(parent, title: str, hint: str, *, placeholder: str = "",
                 suggestions: list[str] | None = None) -> str | None:
    dialog = SimpleNameDialog(parent, title, hint, placeholder=placeholder, suggestions=suggestions)
    return dialog.value() if dialog.exec() == QDialog.DialogCode.Accepted else None
