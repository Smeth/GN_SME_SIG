"""Tests dialogue modification personnel — ordre d'initialisation des widgets."""

from __future__ import annotations

from dataclasses import replace

import pytest
from PySide6.QtWidgets import QApplication

from sme_gend.models.liste_generale import ListeGeneraleRow
from sme_gend.models.structure import StructureRow
from sme_gend.ui.personnel_edit_dialog import PersonnelEditDialog


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


class _FakeReferentiel:
    def grades(self):
        return []

    def position_admin_choices(self):
        return ["Présent"]

    def structures(self):
        return [StructureRow(code="COMGEND", designation="Commandement", ordre_tri=1)]

    def subdivision_arme_choices_for_structure(self, structure_code: str) -> list[str]:
        del structure_code
        return ["Commandement Gendarmerie"]

    def fonction_choices_for_structure(self, structure_code: str) -> list[str]:
        del structure_code
        return ["COMGEND"]


def _sample_row() -> ListeGeneraleRow:
    return ListeGeneraleRow(
        id="123",
        noms="TEST Agent",
        date_naissance=None,
        lieu_naissance=None,
        sexe="M",
        grade="GDB",
        date_grade=None,
        date_service=None,
        ndecision=None,
        matricule_militaire=None,
        matricule_solde=None,
        position_admin="Présent",
        fonction="COMGEND",
        subdivision_arme="Commandement Gendarmerie",
        diplome=None,
        date_obtention=None,
        structure="COMGEND",
        obs=None,
        ordre_tri=None,
        presseance=None,
    )


def test_personnel_edit_dialog_constructs_without_structure_attribute_error(qapp) -> None:
    dlg = PersonnelEditDialog(None, _sample_row(), _FakeReferentiel())  # type: ignore[arg-type]
    assert dlg._structure is not None
    assert dlg._fonction.count() >= 1
    assert dlg._sub_arme.count() >= 1


def test_personnel_edit_dialog_shows_only_canonical_mission(qapp) -> None:
    class _MissionReferentiel(_FakeReferentiel):
        def position_admin_choices(self):
            return ["Mission", "En mission"]

    dlg = PersonnelEditDialog(
        None,
        replace(_sample_row(), position_admin="En mission"),
        _MissionReferentiel(),  # type: ignore[arg-type]
    )

    labels = [dlg._padmin.itemText(i) for i in range(dlg._padmin.count())]
    assert labels.count("Mission") == 1
    assert "En mission" not in labels
    assert dlg._padmin.currentText() == "Mission"



def test_full_personnel_editor_preserves_the_access_join_key(qapp, monkeypatch):
    from dataclasses import replace
    row = replace(_sample_row(), access_join_id="SYNTHETIC-ACCESS-42")
    dlg = PersonnelEditDialog(None, row, _FakeReferentiel())
    # This contract concerns the hidden identity, with no catalog mutation.
    monkeypatch.setattr(dlg, "_structure_code", lambda:"")
    dlg._on_save()
    assert dlg._result is not None
    assert dlg.result_row().id == row.id
    assert dlg.result_row().access_join_id == row.access_join_id



@pytest.mark.parametrize("cancel_position", [False, True])
def test_full_form_prepares_but_never_writes_before_owner_transaction(qapp, monkeypatch, cancel_position):
    from unittest.mock import MagicMock
    from PySide6.QtWidgets import QDialog
    from sme_gend.config.settings import Settings
    row = _sample_row()
    dlg = PersonnelEditDialog(None, row, _FakeReferentiel())
    dlg._settings = Settings(database_path=None)
    monkeypatch.setattr(dlg, "_structure_code", lambda:"")
    writer = MagicMock()
    planner = MagicMock(return_value=False if cancel_position else writer)
    monkeypatch.setattr("sme_gend.services.padmin_satellite_apply.prepare_position_change", planner)
    dlg._on_save()
    planner.assert_called_once()
    writer.assert_not_called()
    assert dlg.result() == (QDialog.DialogCode.Rejected if cancel_position else QDialog.DialogCode.Accepted)


def test_new_form_has_internal_identity_before_any_satellite_prompt(qapp, monkeypatch):
    from dataclasses import replace
    from sme_gend.services.safe_paths import file_key
    row = replace(_sample_row(), id="0", access_join_id=None)
    dlg = PersonnelEditDialog(None, row, _FakeReferentiel())
    key = dlg._original.satellite_join_key()
    assert key.startswith("GEN-APP-")
    assert file_key(key) == key
    monkeypatch.setattr(dlg, "_structure_code", lambda:"")
    dlg._on_save()
    assert dlg.result_row().satellite_join_key() == key
    assert row.access_join_id is None  # The caller's original object is preserved.


class _PositionsReferentiel(_FakeReferentiel):
    def position_admin_choices(self):
        return ["Présent", "Mission", "Malade"]


def _dialog_with_positions(monkeypatch, answers):
    from unittest.mock import MagicMock
    from sme_gend.config.settings import Settings

    dlg = PersonnelEditDialog(None, _sample_row(), _PositionsReferentiel())
    dlg._settings = Settings(database_path=None)
    monkeypatch.setattr(dlg, "_structure_code", lambda: "")
    planner = MagicMock(side_effect=list(answers))
    monkeypatch.setattr("sme_gend.services.padmin_satellite_apply.prepare_position_change", planner)
    return dlg, planner


def _choose(dlg, label):
    """Choix dans la liste (clic) : changement de valeur puis signal « activated »."""
    index = dlg._padmin.findText(label)
    dlg._padmin.setCurrentIndex(index)
    dlg._padmin.activated.emit(index)


def test_choosing_a_position_opens_the_extra_window_once(qapp, monkeypatch):
    from unittest.mock import MagicMock
    writer = MagicMock()
    dlg, planner = _dialog_with_positions(monkeypatch, [writer])
    _choose(dlg, "Mission")
    planner.assert_called_once()
    assert planner.call_args.kwargs["new_padmin"] == "Mission"
    assert dlg._padmin_hint.text().startswith("✓ Informations complémentaires saisies")
    dlg._on_save()
    planner.assert_called_once()           # rien n'est redemandé à l'enregistrement
    assert dlg._pending_position_write is writer
    writer.assert_not_called()             # l'écriture reste dans la transaction de l'appelant


def test_cancelling_the_window_restores_the_previous_position(qapp, monkeypatch):
    dlg, planner = _dialog_with_positions(monkeypatch, [False])
    _choose(dlg, "Malade")
    planner.assert_called_once()
    assert dlg._padmin.currentText() == "Présent"


def test_keyboard_browsing_does_not_open_the_window(qapp, monkeypatch):
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QKeyEvent
    from unittest.mock import MagicMock
    writer = MagicMock()
    dlg, planner = _dialog_with_positions(monkeypatch, [writer])
    dlg.eventFilter(dlg._padmin, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Down, Qt.KeyboardModifier.NoModifier))
    _choose(dlg, "Mission")
    planner.assert_not_called()
    dlg._on_save()                         # demandé à l'enregistrement, comme avant
    planner.assert_called_once()


def test_date_service_is_a_formatted_date_field(qapp, monkeypatch):
    from sme_gend.ui.widgets.date_input import FrenchDateEdit
    dlg = PersonnelEditDialog(None, replace(_sample_row(), date_service="28/01/2016"), _FakeReferentiel())
    assert isinstance(dlg._date_service, FrenchDateEdit)
    assert dlg._date_service.text_for_validation() == "28/01/2016"
    assert dlg._date_service_value() == "28/01/2016"
    dlg._date_service.set_from_text("19/02/2022")
    assert dlg._date_service_value() == "19/02/2022"


@pytest.mark.parametrize("raw", ["03/01/20007", "NGOUANDZA"])
def test_unreadable_date_service_is_kept_unless_replaced(qapp, raw):
    dlg = PersonnelEditDialog(None, replace(_sample_row(), date_service=raw), _FakeReferentiel())
    assert dlg._date_service.is_empty()                  # pas de date devinée (03/01/2000…)
    assert dlg._date_service_value() == raw              # ouvert puis enregistré : rien d'effacé
    assert raw in dlg._date_service.toolTip()
    dlg._date_service.set_from_text("03/01/2007")
    assert dlg._date_service_value() == "03/01/2007"


@pytest.mark.parametrize("raw, shown", [("05//04/2001", "05/04/2001"), ("1/02/2017", "01/02/2017")])
def test_slightly_malformed_date_service_is_normalised(qapp, raw, shown):
    dlg = PersonnelEditDialog(None, replace(_sample_row(), date_service=raw), _FakeReferentiel())
    assert dlg._date_service_value() == shown


def test_matricules_accept_dots():
    from sme_gend.services.validators import validate_personnel_fields
    common = dict(noms="AGENT", date_naissance_str="", date_grade_str="", date_service_str="",
                  date_obtention_str="", ordre_tri_str="", presseance_str="")
    assert not validate_personnel_fields(matricule_militaire="1-01.56.105", matricule_solde="01.107.61773", **common)
    errors = validate_personnel_fields(matricule_militaire="1-01;56", matricule_solde="", **common)
    assert [e.field for e in errors] == ["matricule_militaire"]


def test_fonction_list_offers_creation_entry(qapp, monkeypatch):
    from unittest.mock import MagicMock
    from sme_gend.ui import personnel_edit_dialog as module
    dlg = PersonnelEditDialog(None, _sample_row(), _FakeReferentiel())
    combo = dlg._fonction
    last = combo.count() - 1
    assert combo.itemData(last) == module._NEW_FONCTION and combo.itemText(last).startswith("+ Créer")
    assert dlg._fonction_value() == "COMGEND"                     # choix courant inchangé
    opened = MagicMock()
    monkeypatch.setattr(dlg, "_on_new_fonction", opened)
    monkeypatch.setattr(module.QTimer, "singleShot", lambda _ms, fn: fn())
    combo.setCurrentIndex(last)
    combo.activated.emit(last)
    opened.assert_called_once()
    assert dlg._fonction_value() == "COMGEND"                     # l'entrée n'est jamais enregistrée
    dlg._fill_fonction_combo(preferred="COMGEND")
    assert sum(combo.itemData(i) == module._NEW_FONCTION for i in range(combo.count())) == 1


def test_new_fonction_is_created_and_linked_without_proposals(qapp, monkeypatch):
    from unittest.mock import MagicMock
    from sme_gend.ui import personnel_edit_dialog as module
    ref = _FakeReferentiel()
    ref.fonctions_all = lambda: []
    ref.fonction_ensure_catalog_and_link = MagicMock(return_value=99)
    dlg = PersonnelEditDialog(None, _sample_row(), ref)
    assert not hasattr(dlg, "_btn_fonction_ref")                     # plus de « Gérer… » ici
    monkeypatch.setattr("sme_gend.ui.simple_name_dialog.ask_new_name", lambda *a, **k: "CHEF COURRIER")
    monkeypatch.setattr("sme_gend.ui.reference_task.run_reference_task", lambda parent, title, work: work())
    monkeypatch.setattr("sme_gend.ui.fonction_smart_dialog.open_fonction_smart_dialog",
                        lambda *a, **k: (_ for _ in ()).throw(AssertionError("aucune proposition de liaison")))
    refilled = MagicMock()
    monkeypatch.setattr(dlg, "_fill_fonction_combo", refilled)
    dlg._on_new_fonction()
    ref.fonction_ensure_catalog_and_link.assert_called_once_with("COMGEND", "CHEF COURRIER")
    refilled.assert_called_once_with(preferred="CHEF COURRIER")


def test_new_subdivision_is_attached_to_the_structure(qapp, monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import MagicMock
    from PySide6.QtWidgets import QDialog
    from sme_gend.ui import personnel_edit_dialog as module
    dlg = PersonnelEditDialog(None, _sample_row(), _FakeReferentiel())
    dlg._settings = object()
    monkeypatch.setattr(dlg, "_structure_code", lambda: "COMGEND")
    org = SimpleNamespace(subdivision_editor_snapshot=lambda: "SNAP", change_subdivision=MagicMock())
    monkeypatch.setattr("sme_gend.services.structure_organigram_service.StructureOrganigramService", lambda s: org)
    monkeypatch.setattr(module, "_structure_id", lambda settings, code: 7)
    monkeypatch.setattr("sme_gend.ui.reference_task.run_reference_task", lambda parent, title, work: work())

    class FakeDialog:
        def __init__(self, snapshot, parent):
            assert snapshot == "SNAP"
        def setWindowTitle(self, title):
            assert "COMGEND" in title
        def exec(self):
            return QDialog.DialogCode.Accepted
        def values(self):
            return [124, {"code": "DX", "libelle": "SECTION COURRIER"}, {"code": "TX", "libelle": "SECTION COURRIER"}], "SECTION COURRIER"

    monkeypatch.setattr("sme_gend.ui.subdivision_create_dialog.SubdivisionCreateDialog", FakeDialog)
    refill = MagicMock()
    monkeypatch.setattr(dlg, "_fill_sub_arme_combo", refill)
    dlg._on_new_subdivision()
    args, kwargs = org.change_subdivision.call_args
    assert args == ("create", 7, "COMGEND") and kwargs["label"] == "SECTION COURRIER"
    assert kwargs["expected"] == "SNAP" and kwargs["hierarchy_path"][0] == 124
    refill.assert_called_once_with(preferred="SECTION COURRIER", allow_orphan_on_empty=True)
