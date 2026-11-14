from pathlib import Path
from unittest.mock import Mock

import pytest
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QCoreApplication, QEvent

from sme_gend.config.settings import Settings
from sme_gend.ui.context_banner import ContextBanner
from sme_gend.ui.theme import apply_app_theme

_APP = None


def test_consultation_names_both_months_without_claiming_disk_archive(monkeypatch):
    from types import SimpleNamespace
    from sme_gend.ui import context_banner as module
    global _APP
    _APP = QApplication.instance() or QApplication([])
    monkeypatch.setattr(ContextBanner, 'refresh', lambda self: None)
    monkeypatch.setattr(module, 'resolve_liste_view_mois', lambda _: '2026-09')
    monkeypatch.setattr(module, 'SmeWorkspaceService', lambda _: SimpleNamespace(
        load_active_month_snapshot=lambda: SimpleNamespace(active_month='2026-11')))
    banner = ContextBanner(Settings(database_path=Path('unused')))
    banner.refresh_from_state(SimpleNamespace(locked=True, tabsme_statut=None,
                                              detail='Période absente'))
    assert 'Mois consulté' in banner._lbl_mois.text()
    assert 'Septembre 2026' in banner._lbl_mois.text()
    assert 'Mois de travail' in banner._lbl_source.text()
    assert 'Novembre 2026' in banner._lbl_source.text()
    assert 'Archive' not in banner._lbl_source.text()
    assert '2026-09' in banner._lbl_lock.toolTip()
    banner.close()

@pytest.mark.parametrize('theme', ['light', 'dark'])
@pytest.mark.parametrize('width', [960, 1536])
def test_context_stays_on_one_line(monkeypatch, tmp_path, theme, width):
    global _APP
    app = QApplication.instance() or QApplication([])
    _APP = app
    apply_app_theme(app, theme)
    monkeypatch.setattr(ContextBanner, 'refresh', lambda self: None)
    banner = ContextBanner(Settings(database_path=Path('unused')))
    labels = (banner._lbl_mois, banner._lbl_source, banner._lbl_mysql,
              banner._lbl_lock, banner._lbl_hint)
    banner._lbl_mois.setText('Période : Septembre 2026')
    banner._lbl_source.setText('Source : MySQL · mois affiché')
    banner.set_mysql_status(True, '127.0.0.1:3306/smegend')
    banner._lbl_lock.setText('Saisie bloquée — Fermé')
    banner.set_filter_available(True)
    back, forward = Mock(), Mock()
    banner.set_page_nav_handlers(back, forward)
    banner.set_page_nav_enabled(back=True, forward=True)
    banner.resize(width, banner.sizeHint().height())
    banner.show()
    app.processEvents()
    assert banner.width() == width
    assert banner.height() < 60
    assert len({label.geometry().center().y() for label in labels}) == 1
    assert all(not label.wordWrap() for label in labels)
    banner._btn_nav_back.click()
    banner._btn_nav_forward.click()
    back.assert_called_once()
    forward.assert_called_once()
    assert '127.0.0.1' in banner._lbl_mysql.toolTip()
    banner.grab().save(str(tmp_path / f'banner_{theme}_{width}.png'))
    banner.close()
    banner.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
