"""Structures & subdivisions : rattacher des brigades à leur compagnie (régions RG-…)."""
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtWidgets import QApplication, QInputDialog

from sme_gend.config.settings import Settings
from sme_gend.models.structure import StructureRow
from sme_gend.services import presents_organization as po
from sme_gend.services.presents_organization import OrganizationDraft, OrganizationSnapshot, Unit
import sme_gend.ui.structure_subdivisions_dialog as mod

CIE, BRIG_A, BRIG_B, BUREAU = 10, 11, 12, 13


def _snapshot(parent_of_a=None):
    units = {CIE: Unit(CIE, 1, "COMPAGNIE DE GENDARMERIE TERRITORIALE DE NKAYI"),
             BRIG_A: Unit(BRIG_A, 1, "BRIGADE TERRITORIALE DE NKAYI", parent=parent_of_a),
             BRIG_B: Unit(BRIG_B, 1, "BRIGADE TERRITORIALE DE LOUDIMA"),
             BUREAU: Unit(BUREAU, 1, "BUREAU EMPLOI")}
    draft = OrganizationDraft({1: ("RG-BZA", "Région Bouenza")}, units, [1], list(units))
    return OrganizationSnapshot("2026-10", ("db",), "rev", draft, periods=None)


@pytest.fixture
def dialog(monkeypatch):
    QApplication.instance() or QApplication([])
    settings = Settings(database_path=Path("unused"))
    subs = [SimpleNamespace(libelle=u.label, rsa_id=u.id, from_referentiel=True, agent_count=1)
            for u in _snapshot().draft.units.values()]
    node = SimpleNamespace(code="RG-BZA", structure_id=1, subdivisions=subs)

    class _Org:
        def __init__(self, s):
            self.settings = settings

        def subdivision_editor_snapshot(self):
            return object()

        def fetch_tree(self):
            return [node]

    state = {"snapshot": _snapshot(), "saved": []}

    class _Service:
        def __init__(self, s):
            pass

        def load(self):
            return state["snapshot"]

        def save(self, snapshot, draft):
            state["saved"].append(draft)

    monkeypatch.setattr(mod, "StructureOrganigramService", _Org)
    monkeypatch.setattr(mod, "run_reference_task", lambda parent, title, fn: fn())
    monkeypatch.setattr(mod, "confirm_yes_no", lambda *a, **kw: True)
    monkeypatch.setattr(po, "PresentsOrganizationService", _Service)
    monkeypatch.setattr("sme_gend.services.sme_editing_policy.evaluate_editing_state",
                        lambda *a, **kw: SimpleNamespace(locked=False))
    service = SimpleNamespace(settings=settings)
    d = mod.StructureSubdivisionsDialog(None, service, StructureRow("RG-BZA", "Région Bouenza", None))
    d._state = state
    yield d
    d.deleteLater()


def _select(d, *rsa_ids):
    d._list.clearSelection()
    for i in range(d._list.count()):
        item = d._list.item(i)
        if item.data(256).rsa_id in rsa_ids:
            item.setSelected(True)


def test_region_shows_each_brigade_company_and_no_automatic_link(dialog):
    texts = [dialog._list.item(i).text() for i in range(dialog._list.count())]
    assert not dialog._g_company.isHidden()
    assert any("LOUDIMA" in t and "Compagnie : non rattachée" in t for t in texts)
    assert any("COMPAGNIE" in t and "0 brigade(s) rattachée(s)" in t for t in texts)
    assert not any("BUREAU" in t and "Compagnie" in t for t in texts)        # pas une brigade
    assert dialog._state["saved"] == []                                       # aucune proposition enregistrée


def test_several_brigades_are_attached_to_the_chosen_company(dialog, monkeypatch):
    _select(dialog, BRIG_A, BRIG_B)
    assert dialog._btn_attach_company.isEnabled() and not dialog._btn_detach_company.isEnabled()
    monkeypatch.setattr(QInputDialog, "getItem",
                        staticmethod(lambda *a, **kw: ("COMPAGNIE DE GENDARMERIE TERRITORIALE DE NKAYI", True)))
    dialog._attach_to_company()
    draft = dialog._state["saved"][0]
    assert draft.units[BRIG_A].parent == CIE and draft.units[BRIG_B].parent == CIE


def test_non_brigade_selection_cannot_be_attached(dialog):
    _select(dialog, BUREAU)
    assert not dialog._btn_attach_company.isEnabled()


def test_attached_brigade_can_be_removed_from_its_company(dialog):
    dialog._state["snapshot"] = _snapshot(parent_of_a=CIE)
    dialog._reload_list(silent=True)
    _select(dialog, BRIG_A)
    assert dialog._btn_detach_company.isEnabled()
    dialog._detach_from_company()
    assert dialog._state["saved"][0].units[BRIG_A].parent is None

