from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from sme_gend.services.import_month_hint import suggest_import_month


@pytest.mark.parametrize('path,expected', [
    (r'C:\SME\2026\Septembre\Database\smegend.mdb', '2026-09'),
    (r'C:\SME\2026\Février\smegend.mdb', '2026-02'),
    ('sme_bundle_2026-09_test.mdb', '2026-09'),
    ('sme_bundle_2026_09_test.mdb', '2026-09'),
    ('smegend.mdb', None),
    ('2026/Septembre/2026-11.mdb', None),
    ('2025/2026/Septembre/smegend.mdb', None),
])
def test_path_is_only_a_suggestion_and_conflicts_do_not_choose(path, expected):
    assert suggest_import_month(path) == expected


def test_import_started_in_a_dialog_reaches_the_main_shell():
    from sme_gend.ui.import_liste_generale_wizard import _refresh_imported_month
    show = Mock()
    shell = SimpleNamespace(show_imported_month=show)
    dialog = SimpleNamespace(parentWidget=lambda: shell)
    child = SimpleNamespace(parentWidget=lambda: dialog)
    _refresh_imported_month(child, '2026-09')
    show.assert_called_once_with('2026-09')


def test_selected_import_survives_an_operational_month_change(monkeypatch):
    from sme_gend.ui.shell_window import ShellWindow
    monkeypatch.setattr('sme_gend.services.liste_generale_cache.invalidate_liste_cache', lambda: None)
    view = SimpleNamespace(
        _operational_mois=lambda: '2026-11', _last_operational_mois='2026-10',
        _consultation_mois=None, _apply_month_data_source=Mock(),
        _refresh_period_banner=Mock(), _refresh_active_views_on_month_change=Mock(),
        _home_view=SimpleNamespace(mark_dirty=Mock()),
    )
    view._display_mois = lambda: view._consultation_mois or '2026-11'
    ShellWindow.refresh_for_month_change(view, display_mois='2026-09')
    assert view._consultation_mois == '2026-09'
    view._apply_month_data_source.assert_called_once_with('2026-09')
    assert view._last_operational_mois == '2026-11'
