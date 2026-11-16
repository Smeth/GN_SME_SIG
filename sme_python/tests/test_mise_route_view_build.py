"""Instance de mise en route : la vue se construit (colonnes alignées sur la fiche Access OBS)."""
from PySide6.QtWidgets import QApplication

from sme_gend.ui.views import mise_route_view as module


def test_headers_match_access_fiche():
    assert module.HEADERS == ("✓", "Nom", "Grade", "Structure", "Padmin", "OBS", "Id liste")
    assert module.COL_ID == len(module.HEADERS) - 1


def test_view_builds_without_loading_data(monkeypatch):
    QApplication.instance() or QApplication([])
    monkeypatch.setattr(module, "ListeGeneraleRepository", lambda settings: object())
    monkeypatch.setattr(module, "NumeriqueSatelliteRepository", lambda settings: object())
    view = module.MiseRouteView(settings=object())
    assert view._tbl.columnCount() == len(module.HEADERS)
    assert view._tbl.horizontalHeaderItem(module.HEADERS.index("OBS")).text() == "OBS"
