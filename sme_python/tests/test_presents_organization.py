from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PySide6.QtWidgets import QApplication

from sme_gend.services.presents_organization import OrganizationDraft, Unit
from sme_gend.services.subdivision_organization_order import organized_labels


def draft():
    return OrganizationDraft(
        {1: ('RG-A', 'Région A'), 2: ('RG-B', 'Région B'), 3: ('DPF', 'Direction')},
        {10: Unit(10, 1, 'COMPAGNIE DE GENDARMERIE TERRITORIALE A'),
         11: Unit(11, 1, 'BRIGADE TERRITORIALE B'),
         12: Unit(12, 1, 'BRIGADE TERRITORIALE C'),
         20: Unit(20, 2, 'COMPAGNIE DE GENDARMERIE TERRITORIALE D')},
        [1, 2, 3], [10, 11, 12, 20])


def test_drop_on_company_is_a_link_and_gap_only_changes_order():
    original = draft()
    changed = deepcopy(original)
    changed.move(('unit', 11), ('unit', 10), 'on', 'attach')
    changed.validate(original)
    assert changed.units[11].parent == 10
    changed.move(('unit', 12), ('unit', 10), 'before', 'order')
    assert changed.units[12].parent is None
    assert changed.units[12].structure_id == 1


def test_company_moves_to_another_region_with_its_brigades():
    changed = draft()
    changed.move(('unit', 11), ('unit', 10), 'on', 'attach')
    changed.move(('unit', 10), ('structure', 2), 'on', 'attach')
    assert changed.units[10].structure_id == changed.units[11].structure_id == 2
    assert changed.units[11].parent == 10
    changed.validate(draft())


@pytest.mark.parametrize('source,target,position,mode', [
    (('unit', 10), ('unit', 10), 'on', 'attach'),
    (('unit', 10), ('unit', 20), 'on', 'attach'),
    (('unit', 11), ('unit', 12), 'on', 'attach'),
    (('unit', 11), ('unit', 20), 'before', 'order'),
    (('structure', 1), ('unit', 10), 'on', 'attach'),
])
def test_invalid_targets_cannot_change_the_draft(source, target, position, mode):
    changed = draft()
    original = deepcopy(changed)
    with pytest.raises(ValueError):
        changed.move(source, target, position, mode)
    assert changed == original


def test_detach_and_move_brigade_to_other_company():
    changed = draft()
    changed.move(('unit', 11), ('unit', 20), 'on', 'attach')
    assert changed.units[11].parent == 20 and changed.units[11].structure_id == 2
    changed.move(('unit', 11), ('structure', 2), 'on', 'attach')
    assert changed.units[11].parent is None


def test_duplicate_labels_and_forged_cycles_are_refused():
    changed = draft()
    changed.units[21] = Unit(21, 2, changed.units[11].label)
    changed.order.append(21)
    with pytest.raises(ValueError, match='même nom'):
        changed.move(('unit', 11), ('structure', 2), 'on', 'attach')
    changed = draft()
    changed.units[10].parent = 11
    changed.units[11].parent = 10
    with pytest.raises(ValueError):
        changed.validate(draft())


def test_export_order_and_config_round_trip_keep_links():
    from sme_gend.models.liste_layout import SectionBlock
    labels = ['BRIGADE B', 'AUTRE', 'COMPAGNIE A', 'BRIGADE C']
    parents = {'BRIGADE B': 'COMPAGNIE A', 'BRIGADE C': 'COMPAGNIE A'}
    assert organized_labels(labels, parents) == ['AUTRE', 'COMPAGNIE A', 'BRIGADE B', 'BRIGADE C']
    section = SectionBlock('test', 0, 'RG-A', subdivision_parents=parents)
    assert SectionBlock.from_dict(section.to_dict()).subdivision_parents == parents
    assert set(organized_labels(labels, {'BRIGADE B': 'ABSENT'})) == set(labels)


def test_dialog_preview_is_explicit_and_search_prevents_hidden_moves(monkeypatch):
    from sme_gend.ui.presents_organization_dialog import PresentsOrganizationDialog
    app = QApplication.instance() or QApplication([])
    service = SimpleNamespace(save=Mock(return_value=True))
    snapshot = SimpleNamespace(month='2026-09', draft=draft())
    dialog = PresentsOrganizationDialog(service, snapshot)
    assert not dialog.save_button.isEnabled()
    assert dialog._move(('unit', 11), ('unit', 10), 'on', 'attach')
    assert dialog.save_button.isEnabled()
    assert 'BRIGADE' in dialog.preview.toPlainText()
    service.save.assert_not_called()
    assert dialog.items[('unit', 11)].parent() is dialog.items[('unit', 10)]
    dialog.search.setText('BRIGADE')
    assert not dialog.tree.dragEnabled()
    assert not dialog._move(('unit', 12), ('unit', 10), 'on', 'attach')
    dialog.search.clear()
    monkeypatch.setattr('sme_gend.ui.bg_task.run_with_progress', lambda p,t,l,fn: fn())
    dialog._save()
    service.save.assert_called_once()
    assert dialog.result() == dialog.DialogCode.Accepted
    dialog.close()
    app.processEvents()


def test_native_tree_drop_routes_to_attachment_without_writing(monkeypatch):
    from PySide6.QtCore import QPointF
    from PySide6.QtWidgets import QAbstractItemView
    from sme_gend.ui.presents_organization_dialog import PresentsOrganizationDialog
    app = QApplication.instance() or QApplication([])
    service = SimpleNamespace(save=Mock())
    snapshot = SimpleNamespace(month='2026-09', draft=draft())
    dialog = PresentsOrganizationDialog(service, snapshot)
    dialog.show()
    dialog.tree.expandAll()
    dialog.mode.setCurrentIndex(1)
    dialog.tree.setCurrentItem(dialog.items[('unit', 11)])
    app.processEvents()
    point = dialog.tree.visualItemRect(dialog.items[('unit', 10)]).center()
    monkeypatch.setattr(dialog.tree, 'dropIndicatorPosition', lambda: QAbstractItemView.DropIndicatorPosition.OnItem)
    event = SimpleNamespace(source=lambda: dialog.tree, position=lambda: QPointF(point),
                            acceptProposedAction=Mock(), ignore=Mock())
    dialog.tree.dropEvent(event)
    event.acceptProposedAction.assert_called_once()
    assert dialog.draft.units[11].parent == 10
    service.save.assert_not_called()
    dialog.draft = deepcopy(snapshot.draft)
    dialog.close()
    app.processEvents()


def test_exports_keep_each_person_once_after_grouping_brigades():
    from test_liste_present_populate import _row, _st
    from sme_gend.models.liste_layout import ListeLayoutConfig, SectionBlock
    from sme_gend.services.liste_present_populate import populate_liste_sections
    company, brigade = 'COMPAGNIE DE GENDARMERIE TERRITORIALE A', 'BRIGADE TERRITORIALE B'
    cfg = ListeLayoutConfig(sections=[SectionBlock('test', 0, 'RG-BZV',
        subdivision_order=[brigade, company], subdivision_parents={brigade: company})])
    sections, missing, assigned = populate_liste_sections(cfg,
        [_row(id='1', sub=company), _row(id='2', sub=brigade)], _st('RG-BZV'))
    assert not missing and len(assigned) == 2
    assert [row.id for _, people in sections[0][3] for row in people] == ['1', '2']
