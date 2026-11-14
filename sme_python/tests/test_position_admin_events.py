"""Fiches complémentaires des positions administratives et parcours dossier."""
from datetime import date
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from PySide6.QtWidgets import QApplication, QDialog

from sme_gend.services import padmin_satellite_apply as prompts


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.mark.parametrize("position,kind", [
    ("CongéAdmin", "ADMIN"), ("Détaché", "Détaché"),
    ("Déserteur", "Déserteur"), ("Inst Mise Route", "Inst Mise Route"),
    ("Punis", "Punis"), ("Prison MA", "Prison MA"),
])
@pytest.mark.parametrize("saved", [True, False])
def test_position_prompt_collected_before_write(monkeypatch, position, kind, saved):
    # Le formulaire est saisi avant l'écriture : annuler ne laisse rien en base.
    prompt = MagicMock(return_value=(lambda *a: None) if saved else False)
    monkeypatch.setattr(prompts, "prompt_additional_position_for_row", prompt)
    settings, row = object(), object()
    result = prompts.prepare_position_change(None, settings, row, old_padmin="Présent", new_padmin=position)
    prompt.assert_called_once_with(None, settings, row, kind=kind, prepare_only=True)
    assert callable(result) == saved
    prompt.reset_mock()
    assert prompts.prepare_position_change(None, settings, row, old_padmin=position, new_padmin=position) is True
    prompt.assert_not_called()


@pytest.mark.parametrize("position", ["Malade", "Mission", "StageLocal", "StageEx", "Stage interne"])
def test_existing_position_cancel_keeps_previous_position(monkeypatch, position):
    monkeypatch.setattr(prompts, "prompt_satellite_for_row", lambda *a, **kw: False)
    assert prompts.prepare_position_change(None, object(), object(), old_padmin="Présent", new_padmin=position) is False


@pytest.mark.parametrize("kind,dialog_name,fiche", [
    ("Punis", "PunitionFicheDialog", "punition"),
    ("Prison MA", "PunitionFicheDialog", "punition"),
    ("Inst Mise Route", "MiseRouteFicheDialog", "mise_route"),
])
@pytest.mark.parametrize("result", ["saved", "cancelled", "error"])
def test_punis_and_mise_route_use_the_module_fiche(monkeypatch, kind, dialog_name, fiche, result):
    # Même fiche que les modules : écrite sur la ligne carrière (punition_* / mise_route_*),
    # plus de fiche générique dans l'historique des positions.
    dialog = MagicMock()
    dialog.exec.return_value = QDialog.DialogCode.Rejected if result == "cancelled" else QDialog.DialogCode.Accepted
    dialog.value.return_value = "FICHE"
    monkeypatch.setattr(f"sme_gend.ui.carriere_fiche_dialogs.{dialog_name}", MagicMock(return_value=dialog))
    sat = MagicMock()
    sat.load_punitions.return_value = {}
    sat.load_mises_en_route.return_value = {}
    monkeypatch.setattr(prompts, "NumeriqueSatelliteRepository", lambda s: sat)
    generic = MagicMock()
    monkeypatch.setattr("sme_gend.services.position_admin_events.add_position_event", generic)
    warning = MagicMock()
    monkeypatch.setattr(prompts.QMessageBox, "warning", warning)
    target = sat.save_punition if fiche == "punition" else sat.save_mise_en_route
    if result == "error":
        target.side_effect = RuntimeError("Échec base")
    row = SimpleNamespace(id="11385", noms="Agent test", satellite_join_key=lambda: "42")
    assert prompts.prompt_additional_position_for_row(None, object(), row, kind=kind) == (result == "saved")
    generic.assert_not_called()
    if result == "cancelled":
        target.assert_not_called()
    else:
        target.assert_called_once_with("11385", "FICHE")
    assert warning.called == (result == "error")


@pytest.mark.parametrize("kind", ["Déserteur"])
@pytest.mark.parametrize("result", ["saved", "cancelled", "error"])
def test_event_register_write(monkeypatch, kind, result):
    dialog = MagicMock()
    dialog.exec.return_value = QDialog.DialogCode.Rejected if result == "cancelled" else QDialog.DialogCode.Accepted
    payload = {"date_desertion": "29/10/2026", "observation": "Test"} if kind == "Déserteur" else dict(
        date_debut=date(2026, 10, 29), date_fin=None, lieu="Lieu",
        reference_decision="N°42", observation="Test",
    )
    dialog.values.return_value = payload
    factory = MagicMock(return_value=dialog)
    monkeypatch.setattr("sme_gend.ui.agent_desertion_edit_dialog.AgentDesertionEditDialog", factory)
    events = MagicMock()
    monkeypatch.setattr("sme_gend.services.agent_dossier_events_service.AgentDossierEventsService", lambda s: events)
    save = MagicMock()
    monkeypatch.setattr("sme_gend.services.position_admin_events.add_position_event", save)
    monkeypatch.setattr("sme_gend.config.liste_generale_scope.build_export_mois_context", lambda s: SimpleNamespace(export_mois="2026-10"))
    warning = MagicMock()
    monkeypatch.setattr(prompts.QMessageBox, "warning", warning)
    target = events.add_desertion if kind == "Déserteur" else save
    if result == "error":
        target.side_effect = RuntimeError("Échec base")
    row = SimpleNamespace(noms="Agent test", satellite_join_key=lambda: "42")
    settings = object()
    assert prompts.prompt_additional_position_for_row(None, settings, row, kind=kind) == (result == "saved")
    if result == "cancelled":
        target.assert_not_called()
    elif kind == "Déserteur":
        target.assert_called_once_with("42", **payload)
    else:
        target.assert_called_once_with(settings, "42", position_admin=kind, mois_sme="2026-10", **payload)
    assert warning.called == (result == "error")


def test_conge_position_uses_the_single_leave_type(monkeypatch):
    # CongéAdmin = Congé : la position CongéAdmin ouvre la fiche congé (type ADMIN) ;
    # CongéExp n'est plus une position de congé.
    from sme_gend.services.padmin_satellite_apply import additional_position_kind
    prompt = MagicMock(return_value=True)
    monkeypatch.setattr(prompts, "prompt_admin_conge_for_row", prompt)
    row, settings = object(), object()
    assert additional_position_kind("CongéAdmin") == "ADMIN"
    assert additional_position_kind("CongéExp") is None
    assert prompts.prompt_additional_position_for_row(None, settings, row, kind="ADMIN")
    prompt.assert_called_once_with(None, settings, row)


def _detached_row():
    from sme_gend.models.liste_generale import ListeGeneraleRow
    return ListeGeneraleRow(id="1", noms="Agent", date_naissance=None, lieu_naissance=None,
        grade="MDL", date_grade=None, date_service=None, ndecision="ENG-7",
        matricule_militaire=None, matricule_solde=None, position_admin="Détaché",
        fonction="Chef", subdivision_arme="BR-1", diplome=None, date_obtention=None,
        structure="U001", obs=None, ordre_tri=None, presseance=None, access_join_id="42")


@pytest.mark.parametrize("accepted", [True, False])
def test_detachment_change_asks_access_fiche_then_defers_write(monkeypatch, accepted):
    from sme_gend.services.detachement import DetachementFiche
    fiche = DetachementFiche(date(2026, 10, 4), "DGFE", "Brazzaville", "NDS 42")
    asked = []
    monkeypatch.setattr("sme_gend.ui.detachement_dialog.DetachementDialog.run",
                        classmethod(lambda cls, parent, **kw: asked.append(kw) or (fiche if accepted else None)))
    monkeypatch.setattr("sme_gend.services.detachement.sigle_suggestions", lambda settings: ["DGFE"])
    monkeypatch.setattr("sme_gend.services.detachement.default_detachment_date", lambda settings: date(2026, 10, 1))
    writes = []
    monkeypatch.setattr("sme_gend.services.detachement.write_detachment",
                        lambda settings, row, value, **kw: writes.append((row.id, value)))
    row = _detached_row()
    write = prompts.prepare_position_change(None, object(), row, old_padmin="Présent", new_padmin="Détaché")
    # Pré-remplissage : date au 1er du mois, jamais la subdivision ni le N° d'engagement.
    assert asked[0]["default_date"] == date(2026, 10, 1) and "existing" not in asked[0]
    if not accepted:
        assert write is False and not writes
        return
    assert callable(write) and not writes  # rien n'est écrit avant la transaction de l'appelant
    write()
    assert writes == [("1", fiche)]


def test_write_detachment_sets_access_line_and_dated_fiche(monkeypatch):
    from contextlib import nullcontext
    from sme_gend.services import detachement
    row = _detached_row()
    personnel = MagicMock()
    personnel.get_by_id.return_value = row
    monkeypatch.setattr("sme_gend.services.personnel_service.PersonnelService", lambda settings: personnel)
    monkeypatch.setattr("sme_gend.services.agent_dossier_service.AgentDossierService",
                        lambda settings: SimpleNamespace(agent_id_for_row=lambda r: 9))
    monkeypatch.setattr("sme_gend.services.temporal_events.position_edit", lambda *a, **kw: nullcontext())
    positions = []
    monkeypatch.setattr("sme_gend.services.temporal_events.record_position",
                        lambda settings, aid, label, start, **kw: positions.append((aid, label, start, kw)))
    detachement.write_detachment(object(), row, detachement.DetachementFiche(
        date(2026, 10, 4), " DGFE ", "Brazzaville", "NDS 42"))
    saved = personnel.update_personnel.call_args.args[1]
    assert (saved.position_admin, saved.structure, saved.subdivision_arme, saved.fonction) == (
        "Détaché", "DETACHE", "DGFE", None)
    assert saved.ndecision == "ENG-7"  # N° d'engagement intact
    aid, label, start, kw = positions[0]
    assert (aid, label, start) == (9, "Détaché", date(2026, 10, 4))
    assert (kw["autorite"], kw["lieu"], kw["reference"]) == ("DGFE", "Brazzaville", "NDS 42")


def test_event_persistence_links_agent_and_keeps_all_details(monkeypatch):
    from sme_gend.services.position_admin_events import add_position_event, list_position_events
    cursor = MagicMock()
    cursor.__enter__.return_value = cursor
    cursor.fetchone.return_value = (123,)
    stored = ("Punis", date(2026, 10, 29), None, "Unité", "DEC-1", "Motif", "2026-10")
    listed = ("Détaché", date(2026, 10, 29), None, "DGFE", "Brazzaville", "NDS 42", "2026-10")
    cursor.fetchall.return_value = [listed]
    connection = MagicMock()
    connection.__enter__.return_value = connection
    connection.cursor.return_value = cursor
    repository = MagicMock()
    repository._connect.return_value = connection
    monkeypatch.setattr("sme_gend.repositories.mysql_common.BaseMySQLRepository", lambda settings: repository)
    monkeypatch.setattr("sme_gend.services.sensitive_data_policy.assert_may_mutate_dossier_history", lambda **kw: None)
    monkeypatch.setattr('sme_gend.services.temporal_events.event_period', lambda *a: 1)
    monkeypatch.setattr('sme_gend.services.temporal_events.record_position', lambda *a, **kw: None)
    from contextlib import nullcontext
    monkeypatch.setattr('sme_gend.services.personnel_service._personnel_write', lambda *a, **kw: nullcontext())
    add_position_event(object(), "42", position_admin=stored[0], date_debut=stored[1],
                       date_fin=None, lieu=stored[3], reference_decision=stored[4],
                       observation=stored[5], mois_sme=stored[6])
    sql, params = cursor.execute.call_args.args
    assert any("INSERT INTO agent_position_event" in call.args[0] for call in cursor.execute.call_args_list)
    insert = next(call for call in cursor.execute.call_args_list if "INSERT INTO agent_position_event" in call.args[0])
    assert insert.args[1] == (123, stored[0], date(2026, 10, 1), None, stored[3], None, stored[4], stored[5], stored[6])
    assert list_position_events(object(), "42") == [listed]
    assert "e.autorite, e.lieu, e.reference_decision" in cursor.execute.call_args.args[0]
    assert cursor.execute.call_args.args[1] == ("42",)
