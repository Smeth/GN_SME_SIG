from contextlib import contextmanager
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, MagicMock

import pytest
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

from sme_gend.config.settings import Settings
from sme_gend.services.followup_effectif_movement import record_followup_movements
from sme_gend.ui.followup_effectif_movement_dialog import FollowupMovementDialog, offer_effectif_movement
from sme_gend.ui.views.edition_sme_view import EditionSmeView
from test_edition_sme_editor import _row


@pytest.mark.parametrize('category,duplicate', [('GAIN', False), ('PERTE', False), ('PERTE', True)])
def test_followup_uses_canonical_agent_and_selected_month_without_duplicates(monkeypatch, category, duplicate):
    active = []
    @contextmanager
    def transaction(settings, **kw):
        assert kw == dict(reason='gain_perte', mois='2026-10')
        active.append(True)
        try:
            yield
        finally:
            active.pop()
    monkeypatch.setattr('sme_gend.services.shared_reference_write.shared_data_write', transaction)
    monkeypatch.setattr('sme_gend.services.action_permissions.assert_any_permission', Mock())
    cursor = MagicMock()
    cursor.fetchone.side_effect = [('INTERNAL-NEW-AGENT',), (99,) if duplicate else None]
    connection = MagicMock()
    connection.cursor.return_value.__enter__.return_value = cursor
    mc = MagicMock()
    mc.connect.return_value.__enter__.return_value = connection
    monkeypatch.setattr('sme_gend.repositories.mysql_connection.MySQLConnection', lambda st: mc)
    repository = Mock()
    monkeypatch.setattr('sme_gend.repositories.gain_perte_repository.GainPerteRepository', lambda st: repository)
    def period(cur, month):
        assert active and cur is cursor and month == '2026-10'
        return 10
    monkeypatch.setattr('sme_gend.repositories.gain_perte_write_guard.require_period_open', period)
    def lock(settings, *, carriere_id):
        assert active and carriere_id == '1'
        return 7
    monkeypatch.setattr('sme_gend.repositories.write_guard.lock_agent', lock)
    result = record_followup_movements(object(), [_row('1')], category=category, month='2026-10', reason='AJOUT TEST')
    assert not result.errors
    assert (result.added, result.existing) == ((0, 1) if duplicate else (1, 0))
    assert cursor.execute.call_args.args[1] == (7, 10, category)
    if duplicate:
        repository.insert_row.assert_not_called()
    else:
        saved = repository.insert_row.call_args.args[0]
        assert saved.id == 'INTERNAL-NEW-AGENT' and saved.id != '1'
        assert saved.objet == category and saved.mois_ym == '2026-10' and saved.cdsme == '102026'


def test_followup_refuses_missing_permission_before_database(monkeypatch):
    deny = Mock(side_effect=PermissionError('denied'))
    monkeypatch.setattr('sme_gend.services.action_permissions.assert_any_permission', deny)
    repository = Mock()
    monkeypatch.setattr('sme_gend.repositories.gain_perte_repository.GainPerteRepository', repository)
    with pytest.raises(PermissionError):
        record_followup_movements(object(), [_row()], category='GAIN', month='2026-11', reason='AJOUT')
    repository.assert_not_called()


def test_closed_month_leaves_personnel_untouched_and_inserts_no_movement(monkeypatch):
    from contextlib import nullcontext
    monkeypatch.setattr('sme_gend.services.action_permissions.assert_any_permission', Mock())
    monkeypatch.setattr('sme_gend.services.shared_reference_write.shared_data_write', lambda *a, **kw: nullcontext())
    monkeypatch.setattr('sme_gend.repositories.mysql_connection.MySQLConnection', lambda st: MagicMock())
    monkeypatch.setattr('sme_gend.repositories.gain_perte_write_guard.require_period_open',
                        Mock(side_effect=ValueError('Période clôturée')))
    repository = Mock()
    monkeypatch.setattr('sme_gend.repositories.gain_perte_repository.GainPerteRepository', lambda st: repository)
    row = _row('1')
    result = record_followup_movements(object(), [row], category='GAIN', month='2026-10', reason='AJOUT')
    assert result.added == 0 and result.existing == 0 and 'Période clôturée' in result.errors[0]
    repository.insert_row.assert_not_called()
    assert row.id == '1' and row.structure == 'U001'


@pytest.mark.parametrize('accept_question,accept_dialog', [(False, False), (True, False), (True, True)])
def test_followup_is_optional_and_uses_the_chosen_month(monkeypatch, accept_question, accept_dialog):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(QMessageBox, 'question', lambda *a: QMessageBox.StandardButton.Yes if accept_question else QMessageBox.StandardButton.No)
    monkeypatch.setattr(QMessageBox, 'information', Mock())
    monkeypatch.setattr('sme_gend.services.auth_guard.require_permission', lambda *a: True)
    repository = SimpleNamespace(fetch_month_catalog=lambda: ['2026-11', '2026-10'])
    monkeypatch.setattr('sme_gend.repositories.gain_perte_repository.GainPerteRepository', lambda st: repository)
    monkeypatch.setattr('sme_gend.ui.bg_task.run_with_progress', lambda p,t,s,fn: fn())
    monkeypatch.setattr('sme_gend.ui.bg_task.run_with_determinate_progress', lambda p,t,n,fn: fn(Mock()))
    factory = Mock(return_value=SimpleNamespace(
        exec=lambda: QDialog.DialogCode.Accepted if accept_dialog else QDialog.DialogCode.Rejected,
        values=lambda: ('2026-10', 'DETACHEMENT')))
    monkeypatch.setattr('sme_gend.ui.followup_effectif_movement_dialog.FollowupMovementDialog', factory)
    writer = Mock(return_value=SimpleNamespace(added=1, existing=0, errors=[]))
    monkeypatch.setattr('sme_gend.services.followup_effectif_movement.record_followup_movements', writer)
    offer_effectif_movement(None, object(), [_row()], category='PERTE', default_month='2026-11')
    if accept_question and accept_dialog:
        assert factory.call_args.kwargs['default_month'] == '2026-11'
        assert writer.call_args.kwargs['month'] == '2026-10'
    else:
        writer.assert_not_called()


def test_month_chooser_keeps_default_and_allows_another_month():
    app = QApplication.instance() or QApplication([])
    dialog = FollowupMovementDialog(category='PERTE', count=3, months=['2026-10', '2026-11'],
                                    default_month='2026-11', default_reason='DETACHEMENT')
    assert dialog.values() == ('2026-11', 'DETACHEMENT')
    dialog._month.setCurrentText('2026-10')
    assert dialog.values() == ('2026-10', 'DETACHEMENT')
    dialog.close()


@pytest.mark.parametrize('save_succeeds', [False, True])
def test_new_personnel_offers_gain_only_after_success(monkeypatch, save_succeeds):
    app = QApplication.instance() or QApplication([])
    view = EditionSmeView(Settings(database_path=Path('unused'), mysql_view_mois='2026-11'))
    view._require_editable = lambda: True
    view._ensure_personnel_services = lambda: (Mock(), Mock())
    saved = _row('123')
    monkeypatch.setattr('sme_gend.ui.personnel_dossier_open.dialog_host', lambda parent: parent)
    dialog = SimpleNamespace(exec=lambda: QDialog.DialogCode.Accepted, result_row=lambda: saved, setWindowTitle=Mock())
    monkeypatch.setattr('sme_gend.ui.personnel_edit_dialog.PersonnelEditDialog', lambda *a, **kw: dialog)
    order = []
    def save(*args):
        order.append('save')
        if not save_succeeds:
            raise ValueError('Synthetic creation failure')
        return saved
    monkeypatch.setattr('sme_gend.services.personnel_form_service.save_personnel_form', save)
    view.load_data = lambda **kw: order.append('reload')
    followup = Mock(side_effect=lambda *a, **kw: order.append('offer'))
    monkeypatch.setattr('sme_gend.ui.followup_effectif_movement_dialog.offer_effectif_movement', followup)
    monkeypatch.setattr(QMessageBox, 'critical', Mock())
    view._create_new()
    if save_succeeds:
        assert order == ['save', 'reload', 'offer']
        assert followup.call_args.args[2] == [saved] and followup.call_args.kwargs['category'] == 'GAIN'
    else:
        assert order == ['save']
        followup.assert_not_called()
    view.close()


def test_inline_detachment_does_not_offer_loss(monkeypatch):
    app = QApplication.instance() or QApplication([])
    view = EditionSmeView(Settings(database_path=Path('unused'), mysql_view_mois='2026-11'))
    row = _row('1')
    write = lambda: None
    write.effective_date = date(2026, 10, 20)
    monkeypatch.setattr('sme_gend.services.padmin_satellite_apply.prepare_position_change', lambda *a, **kw: write)
    offer = Mock()
    monkeypatch.setattr('sme_gend.ui.followup_effectif_movement_dialog.offer_effectif_movement', offer)
    view._prepare_padmin_change(row, 'Présent', 'Détaché')
    offer.assert_not_called()
    view.close()
