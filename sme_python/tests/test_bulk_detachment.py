from contextlib import contextmanager
from copy import deepcopy
from dataclasses import replace
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, MagicMock

import pytest
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox
from sme_gend.config.settings import Settings
from sme_gend.services.bulk_detachment import detach_agents, BulkDetachmentResult
from sme_gend.services.detachement import DetachementFiche
from sme_gend.ui.detachement_dialog import DetachementDialog
from sme_gend.ui.views.edition_sme_view import EditionSmeView
from test_edition_sme_editor import _row


def values():
    return DetachementFiche(date(2026, 11, 9), 'ORGANISME TEST', 'Brazzaville', 'NOTE 42')


@pytest.fixture
def dependencies(monkeypatch):
    state = {'saves': [], 'positions': []}
    rows = [_row('1'), _row('2')]
    dossier = Mock()
    dossier.agent_id_for_row.side_effect = lambda row: int(row.id)
    personnel = Mock()
    personnel.get_by_id.side_effect = lambda row_id: rows[int(row_id) - 1]
    personnel.update_personnel.side_effect = lambda before, after, **kw: state['saves'].append((before.id, after, kw))
    monkeypatch.setattr('sme_gend.services.agent_dossier_service.AgentDossierService', lambda settings: dossier)
    monkeypatch.setattr('sme_gend.services.personnel_service.PersonnelService', lambda settings: personnel)
    @contextmanager
    def transaction(*args, **kwargs):
        before = deepcopy(state)
        try:
            yield
        except Exception:
            state.update(before)
            raise
    monkeypatch.setattr('sme_gend.services.personnel_service._personnel_write', transaction)
    monkeypatch.setattr('sme_gend.services.temporal_events.position_edit', lambda *a, **kw: __import__('contextlib').nullcontext())
    monkeypatch.setattr('sme_gend.repositories.write_guard.lock_agent', lambda settings, **kw: kw['agent_id'])
    monkeypatch.setattr('sme_gend.services.action_permissions.assert_any_permission', Mock())
    monkeypatch.setattr('sme_gend.services.sensitive_data_policy.assert_may_edit_personnel', Mock())
    monkeypatch.setattr('sme_gend.services.sme_editing_policy.evaluate_editing_state_for_settings',
                        lambda settings: SimpleNamespace(locked=False))
    def position(settings, aid, label, effective, **kw):
        if aid == 2:
            raise RuntimeError('Synthetic position failure')
        state['positions'].append((aid, label, effective, kw))
    monkeypatch.setattr('sme_gend.services.temporal_events.record_position', position)
    monkeypatch.setattr('sme_gend.services.liste_generale_cache.invalidate_liste_cache', Mock())
    return rows, dossier, personnel, state


def test_line_and_dated_fiche_follow_access_and_are_atomic_per_agent(dependencies):
    rows, dossier, personnel, state = dependencies
    result = detach_agents(object(), rows, values())
    assert result.successful_row_ids == {'1'} and len(result.errors) == 1
    assert len(state['saves']) == 1 and len(state['positions']) == 1
    saved = state['saves'][0][1]
    # Comme dans Access : Padmin Détaché, Structure DETACHE, SubArme = organisme d'accueil.
    assert (saved.position_admin, saved.structure, saved.subdivision_arme, saved.fonction) == (
        'Détaché', 'DETACHE', 'ORGANISME TEST', None)
    # Fiche = TabDetachement : DateDet, Autorite, Lieu, RefNds — rien d'autre.
    assert state['positions'][0][1:3] == ('Détaché', date(2026, 11, 9))
    kw = state['positions'][0][3]
    assert (kw['autorite'], kw['lieu'], kw['reference']) == ('ORGANISME TEST', 'Brazzaville', 'NOTE 42')
    assert 'observation' not in kw and kw['replace_reference'] is False
    assert rows[0].structure == 'U001'  # Worker never mutates a displayed row.


def test_changed_or_locked_situation_is_not_written(dependencies, monkeypatch):
    rows, dossier, personnel, state = dependencies
    personnel.get_by_id.return_value = replace(rows[0], structure='CHANGED')
    personnel.get_by_id.side_effect = None
    result = detach_agents(object(), rows[:1], values())
    assert not result.successful_row_ids and result.errors
    assert not state['saves']
    monkeypatch.setattr('sme_gend.services.sme_editing_policy.evaluate_editing_state_for_settings',
                        lambda settings: SimpleNamespace(locked=True, detail='Période fermée'))
    result = detach_agents(object(), rows[:1], values())
    assert not result.successful_row_ids and 'Période fermée' in result.errors[0]


def test_detachment_dialog_has_only_access_fields(monkeypatch):
    app = QApplication.instance() or QApplication([])
    warning = Mock()
    monkeypatch.setattr(QMessageBox, 'warning', warning)
    dialog = DetachementDialog(agent_label='2 agent(s)')
    from PySide6.QtWidgets import QFormLayout
    form = dialog.findChildren(QFormLayout)[0]
    labels = [form.itemAt(i, QFormLayout.ItemRole.LabelRole).widget().text() for i in range(form.rowCount())]
    # Noms des colonnes Access TabDetachement, pour se retrouver d'un outil à l'autre.
    assert labels == ['DateDet *', 'Autorite *', 'Lieu', 'RefNds']
    dialog._validate()
    assert dialog.value() is None and warning.called
    dialog._date.set_from_text('09/11/2026')
    dialog._autorite.setText(' ORGANISME TEST ')
    dialog._lieu.setText('Brazzaville')
    dialog._reference.setText('NOTE 42')
    dialog._validate()
    assert dialog.result() == QDialog.DialogCode.Accepted
    assert dialog.value() == values()
    dialog.close()


def test_detachment_dialog_prefills_existing_fiche():
    app = QApplication.instance() or QApplication([])
    dialog = DetachementDialog(agent_label='Agent', existing=values())
    dialog._validate()
    assert dialog.value() == values()
    dialog.close()


@pytest.mark.parametrize('accepted', [False, True])
def test_detachment_menu_cancellation_and_partial_success_checks(monkeypatch, accepted):
    app = QApplication.instance() or QApplication([])
    view = EditionSmeView(Settings(database_path=Path('unused'), mysql_view_mois='2026-11'))
    view._model.load([_row('1'), _row('2')], None, [], [], [], [])
    view._model._checked_ids = {'1', '2'}
    view._editing_locked = False
    view._apply_editing_lock = Mock()
    view._require_editable = lambda: True
    view.load_data = Mock()
    view._update_action_buttons()
    monkeypatch.setattr(DetachementDialog, 'run', classmethod(lambda cls, *a, **kw: values() if accepted else None))
    monkeypatch.setattr('sme_gend.services.detachement.sigle_suggestions', lambda settings: [])
    monkeypatch.setattr('sme_gend.ui.confirm_dialogs.confirm_yes_no', lambda *a, **kw: True)
    monkeypatch.setattr('sme_gend.ui.bg_task.run_with_determinate_progress', lambda p, t, n, fn: fn(Mock()))
    writer = Mock(return_value=BulkDetachmentResult({'1'}, ['Agent 2 : failure']))
    monkeypatch.setattr('sme_gend.services.bulk_detachment.detach_agents', writer)
    monkeypatch.setattr(QMessageBox, 'information', Mock())
    followup = Mock()
    monkeypatch.setattr('sme_gend.ui.followup_effectif_movement_dialog.offer_effectif_movement', followup)
    view._act_bulk_detachment.trigger()
    if accepted:
        assert [row.id for row in writer.call_args.args[1]] == ['1', '2']
        assert view._model._checked_ids == {'2'}
        view.load_data.assert_called_once_with(preserve_ui=True)
    else:
        writer.assert_not_called()
        assert view._model._checked_ids == {'1', '2'}
        followup.assert_not_called()
    followup.assert_not_called()
    view.close()


def test_detaches_reference_is_from_dated_event_and_never_changes_cached_grade_reference(monkeypatch):
    from sme_gend.services.detaches_service import DetachesService
    settings = Settings(database_path=Path('unused'), mysql_view_mois='2026-11')
    row = replace(_row('1'), structure='DETACHE', position_admin='Détaché', ndecision='GRADE REF')
    monkeypatch.setattr('sme_gend.services.liste_generale_cache.cached_liste_rows', lambda st: [row])
    monkeypatch.setattr('sme_gend.config.liste_generale_scope.resolve_export_mois', lambda st: '2026-11')
    connection = MagicMock()
    cursor = connection.cursor.return_value.__enter__.return_value
    cursor.fetchall.return_value = [(1, date(2023, 7, 7), 'EMP-PR', 'Brazzaville', 'NOTE 42')]
    mc = MagicMock()
    mc.connect.return_value.__enter__.return_value = connection
    monkeypatch.setattr('sme_gend.repositories.mysql_connection.MySQLConnection', lambda st: mc)
    service = object.__new__(DetachesService)
    service._settings = settings
    result = service.fetch_detaches()
    assert result[0].ndecision == 'NOTE 42' and row.ndecision == 'GRADE REF'
    assert cursor.execute.call_args.args[1] == (date(2026, 11, 30),) * 4 + ('1',)


def test_detaches_never_show_engagement_number_as_note_reference(monkeypatch):
    # Sans fiche détachement, « Réf. note » reste vide : le N° de décision
    # d'engagement de la liste générale n'est pas une référence de détachement.
    from sme_gend.services.detaches_service import DetachesService
    settings = Settings(database_path=Path('unused'), mysql_view_mois='2026-11')
    row = replace(_row('1'), structure='DETACHE', position_admin='Détaché', ndecision='ENG 7')
    monkeypatch.setattr('sme_gend.services.liste_generale_cache.cached_liste_rows', lambda st: [row])
    monkeypatch.setattr('sme_gend.config.liste_generale_scope.resolve_export_mois', lambda st: '2026-11')
    connection = MagicMock()
    connection.cursor.return_value.__enter__.return_value.fetchall.return_value = []
    mc = MagicMock()
    mc.connect.return_value.__enter__.return_value = connection
    monkeypatch.setattr('sme_gend.repositories.mysql_connection.MySQLConnection', lambda st: mc)
    service = object.__new__(DetachesService)
    service._settings = settings
    assert service.fetch_detaches()[0].ndecision is None
