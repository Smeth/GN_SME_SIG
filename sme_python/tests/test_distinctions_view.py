"""Médailles & décorations : nomenclature congolaise, grade de la distinction, écran sans import/export."""
from datetime import date
from types import SimpleNamespace

import pytest
from PySide6.QtWidgets import QApplication, QPushButton

from sme_gend.models.distinction_ref import AgentDistinctionRow, DistinctionRefRow
from sme_gend.services.distinction_nomenclature import (
    CONGO_DECORATIONS, CONGO_MEDAILLES, LEGACY_FRENCH_SEED, distinction_type_label, grade_suggestions,
    label_with_grade,
)
from sme_gend.ui.views.distinction_referentiel_view import AttributionLine, DistinctionsView, NomenclatureEntry


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def test_nomenclature_is_congolese_and_unique():
    names = [d[1] for d in CONGO_DECORATIONS] + [m[1] for m in CONGO_MEDAILLES]
    assert "Ordre du Mérite congolais" in names and "Ordre du Dévouement congolais" in names
    assert "Médaille d'honneur" in names
    assert not {"Légion d'honneur", "Ordre national du Mérite"} & set(names)
    codes = [d[0] for d in CONGO_DECORATIONS + CONGO_MEDAILLES]
    assert len(codes) == len(set(codes))
    old = {c for pairs in LEGACY_FRENCH_SEED.values() for c, _ in pairs}
    assert not old & set(codes)
    # Seul rang établi par les sources : le Dévouement suit immédiatement le Mérite congolais.
    ranks = {d[0]: d[4] for d in CONGO_DECORATIONS}
    assert ranks["OMC"] < ranks["ODC"] < min(r for c, r in ranks.items() if c not in ("OMC", "ODC"))


def test_type_and_grade_helpers():
    assert distinction_type_label("decoration", "Ordre national") == "Ordre"
    assert distinction_type_label("decoration", "Décoration militaire") == "Décoration"
    assert distinction_type_label("medaille", None) == "Médaille"
    assert "Chevalier" in grade_suggestions("decoration", "Ordre national")
    assert grade_suggestions("medaille", "Médaille d'honneur") == ("Bronze", "Argent", "Or")
    assert grade_suggestions("medaille", "Médaille commémorative") == ()
    assert label_with_grade("Ordre du Mérite congolais", "Officier") == "Ordre du Mérite congolais — Officier"
    assert label_with_grade("Médaille d'honneur", None) == "Médaille d'honneur"


def test_screen_has_no_import_export_buttons(app):
    view = DistinctionsView(SimpleNamespace())
    labels = {b.text() for b in view.findChildren(QPushButton)}
    assert not {"Modèle Excel…", "Importer Excel / CSV…", "Exporter attributions…"} & labels
    assert "Attribuer…" in labels
    assert [view._tabs.tabText(i) for i in range(view._tabs.count())] == ["Attributions", "Nomenclature"]


def test_attributions_filter_and_holders(app):
    view = DistinctionsView(SimpleNamespace())
    omc = DistinctionRefRow(1, "OMC", "Ordre du Mérite congolais", categorie="Ordre national", ordre_preseance=10)
    mh = DistinctionRefRow(2, "MH", "Médaille d'honneur", categorie="Médaille d'honneur", ordre_preseance=100)
    view._entries = [NomenclatureEntry("decoration", omc, 1), NomenclatureEntry("medaille", mh, 1)]
    view._lines = [
        AttributionLine(10, "23004", "ATIPO Jean", "decoration", 1, "Ordre du Mérite congolais", "Chevalier",
                        date(2024, 8, 15), "D-2024-12", grade="CLM", structure="CS-DPF"),
        AttributionLine(11, "23195", "PEYA Jean Bruno", "medaille", 2, "Médaille d'honneur", "Or", None, None),
    ]
    view._fill_filter()
    view._fill_attributions()
    view._fill_nomenclature()
    assert view._attr_table.rowCount() == 2
    assert view._attr_table.item(0, 4).text() == "Ordre du Mérite congolais — Chevalier"
    assert view._attr_table.item(0, 5).text() == "15/08/2024"
    assert view._nom_table.item(0, 0).text() == "Ordre" and view._nom_table.item(0, 5).text() == "1"
    view._nom_table.selectRow(1)
    view._show_holders()                          # double-clic : titulaires de la médaille
    assert [line.noms for line in view._shown_lines] == ["PEYA Jean Bruno"]
    view._attr_filter.setCurrentIndex(0)
    view._attr_search.setText("merite chevalier")
    assert [line.noms for line in view._shown_lines] == ["ATIPO Jean"]


def test_edit_dialog_returns_grade_and_single_list(app):
    from sme_gend.ui.agent_distinction_edit_dialog import AgentDistinctionEditDialog

    omc = DistinctionRefRow(1, "OMC", "Ordre du Mérite congolais", categorie="Ordre national")
    mh = DistinctionRefRow(2, "MH", "Médaille d'honneur", categorie="Médaille d'honneur")
    existing = AgentDistinctionRow(5, 7, "medaille", ref_medaille_id=2, libelle="Médaille d'honneur",
                                   grade_distinction="Argent")
    dialog = AgentDistinctionEditDialog(None, medailles=[mh], decorations=[omc], existing=existing)
    assert dialog._ref.count() == 2 and dialog._ref.currentText().startswith("Médaille d'honneur")
    assert dialog._grade.currentText() == "Argent"
    dialog._grade.setCurrentText("Or")
    dialog._on_ok()
    values = dialog.values()
    assert values["kind"] == "medaille" and values["ref_medaille_id"] == 2 and values["ref_decoration_id"] is None
    assert values["grade_distinction"] == "Or"
    dialog._ref.setCurrentIndex(0)
    assert [dialog._grade.itemText(i) for i in range(dialog._grade.count())][1:] == [
        "Chevalier", "Officier", "Commandeur", "Grand officier", "Grand-croix"]
