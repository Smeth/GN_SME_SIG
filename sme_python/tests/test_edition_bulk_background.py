import time
from datetime import datetime
from unittest.mock import Mock

import pytest
from PySide6.QtCore import QThread, QTimer
from PySide6.QtWidgets import QApplication, QWidget

from sme_gend.ui.views.edition_sme_view import EditionSmeView, _EditionModel
from test_edition_sme_editor import _row


@pytest.mark.parametrize('method,args', [
    ('bulk_set_grade', ('ADC', datetime(2026, 11, 9))),
    ('bulk_set_field', ('structure', 'U002')),
])
def test_bulk_writes_leave_gui_responsive_and_publish_history_on_gui(method, args):
    app = QApplication.instance() or QApplication([])
    threads, ticks, publications = [], [], []

    class Personnel:
        def update_personnel(self, before, after):
            threads.append(QThread.currentThread())
            time.sleep(.04)
            if before.id == '2':
                raise RuntimeError('Synthetic failure')

    model = _EditionModel()
    model.load([_row('1'), _row('2')], None, [], [], [], [], personnel=Personnel())
    model._checked_ids = {'1', '2', 'outside'}
    model.dataChanged.connect(lambda *args: publications.append(QThread.currentThread()))
    parent = QWidget()
    parent._model = model
    parent._update_action_buttons = Mock()
    parent._update_count = Mock()
    timer = QTimer()
    timer.timeout.connect(lambda: ticks.append(True))
    timer.start(5)
    try:
        updated, unchanged, errors = EditionSmeView._run_bulk_edit(parent, method, [0, 1], *args)
    finally:
        timer.stop()
        parent.close()
    assert updated == 1 and unchanged == 0 and len(errors) == 1
    assert ticks and all(thread != app.thread() for thread in threads)
    assert publications == [app.thread()]
    assert model._checked_ids == {'2', 'outside'}
    assert len(model._session_log) == 1 and model.active_undo_count() == 1
    assert model._rows[1].grade == 'MDL' and model._rows[1].structure == 'U001'
    assert model._rows[0].grade == ('ADC' if method == 'bulk_set_grade' else 'MDL')
    assert model._rows[0].structure == ('U002' if method == 'bulk_set_field' else 'U001')


def test_unchanged_rows_are_successful_and_unconfirmed_operation_keeps_checks(monkeypatch):
    app = QApplication.instance() or QApplication([])
    model = _EditionModel()
    model.load([_row('1')], None, [], [], [], [])
    model._checked_ids = {'1'}
    parent = QWidget()
    parent._model = model
    parent._update_action_buttons = Mock()
    parent._update_count = Mock()
    successful = set()
    assert model.bulk_set_field([0], 'structure', 'U001', successful_ids=successful) == (0, 1, [])
    assert successful == {'1'}
    monkeypatch.setattr('sme_gend.ui.bg_task.run_with_determinate_progress', lambda *args: None)
    result = EditionSmeView._run_bulk_edit(parent, 'bulk_set_field', [0], 'structure', 'U002')
    assert result[2] and model._checked_ids == {'1'}
    parent.close()


def test_unchecking_successes_updates_checked_only_filter():
    from sme_gend.ui.views.edition_sme_view import _EditionFilterProxy
    app = QApplication.instance() or QApplication([])
    model = _EditionModel()
    model.load([_row('1'), _row('2')], None, [], [], [], [])
    model._checked_ids = {'1', '2'}
    proxy = _EditionFilterProxy()
    proxy.setSourceModel(model)
    proxy.set_checked_only(True)
    assert proxy.rowCount() == 2
    model.uncheck_ids({'1'})
    assert proxy.rowCount() == 1
    assert proxy.mapToSource(proxy.index(0, 0)).row() == 1
