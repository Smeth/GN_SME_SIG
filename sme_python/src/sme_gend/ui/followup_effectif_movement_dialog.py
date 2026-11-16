"""Ask for a monthly gain/loss only after the original action has succeeded."""
from copy import deepcopy
from sme_gend.ui.widgets.required_note import required_fields_note
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFormLayout,
                              QLabel, QLineEdit, QMessageBox, QVBoxLayout)


class FollowupMovementDialog(QDialog):
    def __init__(self, parent=None, *, category, count, months, default_month, default_reason):
        super().__init__(parent)
        self.setWindowTitle('Enregistrer comme gain' if category == 'GAIN' else 'Enregistrer comme perte')
        self.setMinimumWidth(430)
        self._month = QComboBox()
        choices = sorted(set(months or []) | ({default_month} if default_month else set()), reverse=True)
        self._month.addItems(choices)
        if default_month:
            self._month.setCurrentText(default_month)
        self._reason = QLineEdit(default_reason)
        self._reason.setMaxLength(255)
        form = QFormLayout()
        form.addRow('Mois concerné *', self._month)
        form.addRow('Motif *', self._reason)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText('Enregistrer')
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText('Ignorer')
        buttons.accepted.connect(self._validate)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(f'{count} agent(s) concerné(s).'))
        layout.addLayout(form)
        layout.addWidget(required_fields_note())
        note = QLabel('Cette déclaration concerne uniquement Gains & Pertes.\n'
                      'L’agent créé ou le détachement reste enregistré si vous ignorez cette étape.')
        note.setWordWrap(True)
        layout.addWidget(note)
        layout.addWidget(buttons)

    def _validate(self):
        if not self._month.currentText() or not self._reason.text().strip():
            QMessageBox.warning(self, 'Mouvement', 'Choisissez le mois et renseignez le motif.')
            return
        self.accept()

    def values(self):
        return self._month.currentText(), self._reason.text().strip()


def offer_effectif_movement(parent, settings, rows, *, category, default_month=None):
    from sme_gend.ui.bg_task import run_with_progress, run_with_determinate_progress
    from sme_gend.services.auth_guard import require_permission
    from sme_gend.repositories.gain_perte_repository import GainPerteRepository
    from sme_gend.services.followup_effectif_movement import record_followup_movements
    from sme_gend.config.liste_generale_scope import resolve_export_mois

    rows = deepcopy(rows)
    if not rows:
        return
    word = 'gain' if category == 'GAIN' else 'perte'
    text = (f'L’agent est enregistré. Voulez-vous le déclarer comme {word} ?' if category == 'GAIN'
            else f'Le détachement est enregistré. Déclarer les {len(rows)} agent(s) comme perte ?')
    if QMessageBox.question(parent, 'Gains & Pertes', text,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
        return
    if not require_permission(parent, 'effectifs.edition'):
        return
    months = run_with_progress(parent, 'Gains & Pertes', 'Chargement des mois…',
                               lambda: GainPerteRepository(settings).fetch_month_catalog())
    if months is None:
        return
    dialog = FollowupMovementDialog(parent, category=category, count=len(rows), months=months,
        default_month=default_month or resolve_export_mois(settings),
        default_reason='AJOUT' if category == 'GAIN' else 'DETACHEMENT')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return
    month, reason = dialog.values()
    result = run_with_determinate_progress(parent, 'Gains & Pertes', len(rows),
        lambda report: record_followup_movements(settings, rows, category=category, month=month, reason=reason, report=report))
    if result is None:
        return
    message = f'{result.added} mouvement(s) enregistré(s) pour {month}, {result.existing} déjà présent(s).'
    if result.errors:
        message += '\n\n' + '\n'.join(result.errors[:12])
        message += '\n\nL’agent créé ou le détachement reste enregistré.'
    QMessageBox.information(parent, 'Gains & Pertes', message)
