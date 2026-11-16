"""Menu clic droit d'Edition SME : actions sur la ligne cliquée, actions groupées, pas d'action globale."""
from dataclasses import fields
from pathlib import Path
from unittest.mock import Mock

import pytest
from PySide6.QtCore import QItemSelectionModel
from PySide6.QtWidgets import QApplication, QMenu

from sme_gend.config.settings import Settings
from sme_gend.models.liste_generale import ListeGeneraleRow
from sme_gend.ui.views.edition_sme_view import _COL_IDX, EditionSmeView


def _row(rid, name):
    values = {f.name: None for f in fields(ListeGeneraleRow)}
    values.update(id=rid, noms=name, grade="MDL", position_admin="Présent", structure="U1",
                  subdivision_arme="SUB-A")
    return ListeGeneraleRow(**values)


@pytest.fixture
def view(monkeypatch):
    QApplication.instance() or QApplication([])
    v = EditionSmeView(Settings(database_path=Path("unused"), mysql_view_mois="2026-10"))
    v._model.load([_row("1", "AGENT UN"), _row("2", "AGENT DEUX"), _row("3", "AGENT TROIS")],
                  None, [], [], [], [])
    v._editing_locked = False
    shown = {}

    class _CapturedMenu(QMenu):
        def exec(self, *a, **kw):  # noqa: A003 - même nom que Qt
            shown["menu"] = self

    monkeypatch.setattr("sme_gend.ui.views.edition_sme_view.QMenu", _CapturedMenu)
    v._shown = shown
    yield v
    v.close()


def _open_menu(view, row, column):
    index = view._proxy.index(row, _COL_IDX[column])
    view._on_context_menu(view._table.visualRect(index).center())
    menu = view._shown["menu"]
    return menu, [a.text() for a in menu.actions()]


def _select(view, rows):
    sm = view._table.selectionModel()
    sm.clearSelection()
    for r in rows:
        sm.select(view._proxy.index(r, 0), QItemSelectionModel.SelectionFlag.Select
                  | QItemSelectionModel.SelectionFlag.Rows)


def test_row_actions_target_the_clicked_row_even_with_multi_selection(view, monkeypatch):
    _select(view, [0, 1, 2])
    menu, texts = _open_menu(view, 1, "noms")
    assert "AGENT DEUX" in texts                                   # la ligne visée est nommée
    opened = []
    monkeypatch.setattr(view, "_action_fiche_summary",
                        lambda: opened.append(view._rows_for_row_action()))
    menu, _ = _open_menu(view, 1, "noms")
    next(a for a in menu.actions() if a.text().strip() == "Résumé rapide").trigger()
    assert opened == [[1]]                                         # ligne cliquée, pas la sélection
    assert view._rows_for_row_action() == [0, 1, 2]                # la sélection n'est pas touchée


def test_multi_selection_offers_bulk_actions_and_no_global_actions(view):
    _select(view, [0, 1, 2])
    _, texts = _open_menu(view, 0, "noms")
    assert "3 lignes sélectionnées" in texts
    assert any(t.strip() == "Actions groupées" for t in texts)
    assert any(t.strip().startswith("Supprimer (3)") for t in texts)
    assert not any("Nouveau personnel" in t or "Importer CSV" in t for t in texts)


def test_single_row_menu_has_no_bulk_section(view):
    _select(view, [0])
    _, texts = _open_menu(view, 0, "noms")
    assert not any("lignes sélectionnées" in t for t in texts)


def test_subdivision_cell_offers_the_subdivision_filter(view):
    _, texts = _open_menu(view, 0, "subdivision_arme")
    assert "Filtrer : subdivision « SUB-A »" in texts


def test_csv_import_is_removed_but_csv_export_remains(view):
    entries = [a.text() for a in view._btn_export_menu.menu().actions()]
    assert not any("Importer" in t for t in entries) and "Exporter CSV…" in entries
    assert not hasattr(view, "_btn_import_csv") and not hasattr(view, "_import_csv_updates")


def test_undo_label_says_what_will_be_undone(view):
    assert view._undo_menu_label() == "Annuler dernière modification"
    view._model._undo_group = 7
    for row in view._model._rows[:2]:
        view._model._record_change(row, "structure", "U1", "U2")
    view._model._undo_group = None
    assert view._undo_menu_label() == "Annuler : Structure — 2 lignes"
