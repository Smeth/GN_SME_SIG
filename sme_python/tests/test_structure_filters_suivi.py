"""Filtre par structure dans les sous-modules « Suivi administratif et activités »."""
from dataclasses import fields
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from sme_gend.models.liste_generale import ListeGeneraleRow
from sme_gend.ui.structure_filter import ALL_STRUCTURES, make_structure_filter, refresh_structure_filter


def row(**kw):
    values = {f.name: None for f in fields(ListeGeneraleRow)}
    values.update(dict(id='1', noms='AGENT', grade='GND', structure='U1'), **kw)
    return ListeGeneraleRow(**values)


@pytest.fixture(scope='module')
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def _select(combo, value):
    combo.setCurrentIndex(combo.findData(value))


def test_helper_lists_structures_and_keeps_choice(app):
    calls = []
    combo = make_structure_filter(lambda *_: calls.append(1))
    assert refresh_structure_filter(combo, ['U2', None, ' U1 ', 'U2']) is None
    assert [combo.itemText(i) for i in range(combo.count())] == [ALL_STRUCTURES, 'U1', 'U2']
    _select(combo, 'U2')
    assert refresh_structure_filter(combo, ['U1', 'U2', 'U3']) == 'U2'
    # Structure disparue : retour à « Toutes les structures ».
    assert refresh_structure_filter(combo, ['U1']) is None


def test_gain_perte_filters_on_agent_structure(app):
    from PySide6.QtWidgets import QLineEdit, QTableWidget
    from sme_gend.models.gain_perte import GainPerteRow
    from sme_gend.services.personnel_list_order import GradeSortHelper
    from sme_gend.ui.views.gain_perte_view import GainPerteView
    rows = [GainPerteRow('1', 'GND', 'A', 'GAIN', '022026', 'AJOUT', structure_code='U1'),
            GainPerteRow('2', 'GND', 'B', 'PERTE', '022026', 'DECES', structure_code='U2')]
    view = SimpleNamespace(_filter='ALL', _search=QLineEdit(), _table=QTableWidget(0, 7), _count_lbl=MagicMock(),
                           _filter_structure=make_structure_filter(lambda *_: None))
    view._current_period_scope = lambda: ('2026-02', 2026)
    view._gaps_for_month = lambda m: []
    view._scoped_base_rows = lambda m, y: list(rows)
    view._ensure_grade_sort = lambda: GradeSortHelper([])
    for name in ('_update_stat_chips', '_update_summary', '_update_gap_banner', '_update_crud_lock'):
        setattr(view, name, MagicMock())
    GainPerteView._apply_filter(view)
    assert len(view._displayed_rows) == 2
    _select(view._filter_structure, 'U2')
    GainPerteView._apply_filter(view)
    assert [r.id for r in view._displayed_rows] == ['2']


def test_gain_perte_rows_carry_structure_from_mysql():
    from sme_gend.repositories.mysql_bundle_repositories import MySQLGainPerteRepository, _gain_row_from_mouvement
    assert 'structure_code' in MySQLGainPerteRepository._SELECT_MVT
    built = _gain_row_from_mouvement(('42', 'GND', 'A', 'PERTE', '022026', 'DECES', '2026-02', None, 7, 'rev', 'BR-1'))
    assert built.structure_code == 'BR-1' and built.write_token == (7, 'rev')


def test_deleted_personnel_panel_filters_on_structure(app, monkeypatch):
    from sme_gend.ui import deleted_personnel_panel as mod
    entries = [SimpleNamespace(row=row(id='1', structure='U1'), ts_utc='', display_name='A', loss_motif='',
                               deleted_career_id='1', edited_by='', sme_mois_context='', status=None, status_detail=''),
               SimpleNamespace(row=row(id='2', structure='U2'), ts_utc='', display_name='B', loss_motif='',
                               deleted_career_id='2', edited_by='', sme_mois_context='', status=None, status_detail='')]
    monkeypatch.setattr(mod, 'format_deleted_status', lambda e: 'ok')
    panel = SimpleNamespace(_entries=entries, _model=mod._DeletedPersonnelModel(),
                            _filter_structure=make_structure_filter(lambda *_: None), _rebuild_table_view=MagicMock())
    mod.DeletedPersonnelPanel._apply_structure_filter(panel)
    assert panel._model.row_count() == 2
    assert 'Structure' in mod._DeletedPersonnelModel.HEADERS
    _select(panel._filter_structure, 'U1')
    mod.DeletedPersonnelPanel._apply_structure_filter(panel)
    assert panel._model.row_count() == 1 and panel._model.entry_at(0) is entries[0]


def test_malade_and_punis_tabs_filter_on_structure(app, monkeypatch):
    from PySide6.QtWidgets import QLineEdit
    from sme_gend.ui.views.malade_punis_view import MaladePunisView
    rows = [row(id='1', structure='U1'), row(id='2', structure='U2')]
    view = SimpleNamespace(_search_malade=QLineEdit(), _search_punis=QLineEdit(),
                           _malade_rows_all=list(rows), _malade_rows_history_extra=[], _punis_rows_all=list(rows),
                           _filter_structure_malade=make_structure_filter(lambda *_: None),
                           _filter_structure_punis=make_structure_filter(lambda *_: None),
                           _malade_detail_for_row=lambda r: None, _fill_malade_table=MagicMock(),
                           _fill_punis_table=MagicMock(), _update_summary=MagicMock())
    MaladePunisView._apply_malade_search(view)
    MaladePunisView._apply_punis_search(view)
    assert len(view._malade_rows) == 2 and len(view._punis_rows) == 2
    _select(view._filter_structure_malade, 'U1')
    _select(view._filter_structure_punis, 'U2')
    MaladePunisView._apply_malade_search(view)
    MaladePunisView._apply_punis_search(view)
    assert [r.id for r in view._malade_rows] == ['1'] and [r.id for r in view._punis_rows] == ['2']


def test_stages_tabs_filter_on_structure(app):
    from PySide6.QtWidgets import QComboBox, QLineEdit
    from sme_gend.ui.views.stages_view import StagesView
    rows = [row(id='1', structure='U1'), row(id='2', structure='U2')]
    nature = QComboBox()
    nature.addItem('Toutes', None)
    view = SimpleNamespace(_structure_filters={'local': make_structure_filter(lambda *_: None)},
                           _rows_local=[], _fill_table=MagicMock(), _update_summary=MagicMock())
    view._search_for = lambda kind: QLineEdit()
    view._nature_combo_for = lambda kind: nature
    view._details_for = lambda kind: {}
    view._rows_all_for = lambda kind: list(rows)
    view._active_stage_kind = lambda: 'local'
    StagesView._apply_filters(view, 'local')
    assert len(view._rows_local) == 2
    _select(view._structure_filters['local'], 'U2')
    StagesView._apply_filters(view, 'local')
    assert [r.id for r in view._rows_local] == ['2']
