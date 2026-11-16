"""Ctrl+Z d'une action groupée : un seul Ctrl+Z annule toutes les lignes, historique compris."""
from contextlib import nullcontext
from dataclasses import fields, replace
from types import SimpleNamespace

import pytest

from sme_gend.models.liste_generale import ListeGeneraleRow


def _row(rid, **kw):
    values = {f.name: None for f in fields(ListeGeneraleRow)}
    values.update(id=rid, noms=f"AGENT {rid}", grade="MDL", position_admin="Présent", structure="U1",
                  fonction=None)
    values.update(kw)
    return ListeGeneraleRow(**values)


@pytest.fixture
def model(monkeypatch):
    from PySide6.QtWidgets import QApplication
    from sme_gend.services.position_change_undo import PositionState
    from sme_gend.ui.views.edition_sme_view import _EditionModel
    QApplication.instance() or QApplication([])
    db = {"1": _row("1"), "2": _row("2")}
    counter = iter(range(1000))
    # Chaque saisie produit un historique différent avant/après : la copie est non vide.
    monkeypatch.setattr("sme_gend.services.position_change_undo.capture_position_state",
                        lambda s, cid: PositionState(7, {"agent_affectation": {next(counter): {"id": 1}}}, {}))
    monkeypatch.setattr("sme_gend.services.personnel_service._personnel_write", lambda *a, **kw: nullcontext())
    reverts = []
    monkeypatch.setattr("sme_gend.services.position_change_undo.revert_position_change",
                        lambda settings, undo, carriere_id: reverts.append(carriere_id))
    monkeypatch.setattr("sme_gend.services.sensitive_data_policy.assert_may_edit_personnel", lambda: None)
    monkeypatch.setattr("sme_gend.services.agent_dossier_sync.validate_monthly_history_edit", lambda a, b: None)
    monkeypatch.setattr("sme_gend.services.audit_log.append_personnel_audit", lambda **kw: None)
    personnel = SimpleNamespace(update_personnel=lambda b, a: db.__setitem__(a.id, a),
                                get_by_id=lambda rid: db[rid])
    m = _EditionModel()
    settings = SimpleNamespace(mysql_view_mois="2026-10")
    m.load([db["1"], db["2"]], None, [], [], [], [], personnel=personnel, settings=settings)
    m._db, m._reverts, m._settings_ns = db, reverts, settings
    return m


def test_one_ctrl_z_undoes_a_whole_bulk_structure_change(model):
    updated, _, errors = model.bulk_set_field([0, 1], "structure", "U2")
    assert updated == 2 and not errors
    assert model.active_undo_count() == 2
    message = model.undo_last()
    assert message.startswith("Annulé : action groupée — 2 ligne(s)")
    assert model.active_undo_count() == 0
    assert sorted(model._reverts) == ["1", "2"]                    # historique restauré pour les deux
    assert [r.structure for r in model._rows] == ["U1", "U1"]


def test_external_bulk_action_is_undone_with_full_rows(model):
    before = [replace(r) for r in model._rows]
    # Action faite hors du tableau (ex. détachement groupé) : la base change, la vue recharge.
    for r in model._rows:
        model._db[r.id] = replace(r, position_admin="Détaché", structure="DETACHE")
    sink = {"1": object(), "2": object()}
    assert model.record_external_undo(before, sink, field="position_admin", new_val="Détaché") == 2
    reloaded = [model._db["1"], model._db["2"]]
    model.load(reloaded, None, [], [], [], [], personnel=model._personnel, settings=model._settings_ns,
               keep_history=True)
    assert model.active_undo_count() == 2                           # rechargement du même mois : gardé
    assert model.undo_last().startswith("Annulé : action groupée — 2 ligne(s)")
    assert [(r.position_admin, r.structure) for r in model._rows] == [("Présent", "U1"), ("Présent", "U1")]


def test_reload_of_another_month_clears_undo(model):
    model.bulk_set_field([0], "structure", "U2")
    other = SimpleNamespace(mysql_view_mois="2026-11")
    model.load(list(model._rows), None, [], [], [], [], personnel=model._personnel, settings=other,
               keep_history=True)
    assert model.active_undo_count() == 0


def test_bulk_sexe_is_saved_normalised_and_undone_in_one_step(model):
    before = [r.sexe for r in model._rows]
    assert "F" not in before
    assert model.bulk_set_field([0, 1], "sexe", "f") == (2, 0, [])
    assert [r.sexe for r in model._rows] == ["F", "F"]
    assert model.bulk_set_field([0], "sexe", "X") == (0, 0, ["Sexe attendu : M ou F."])
    assert model.undo_last().startswith("Annulé : action groupée — 2 ligne(s)")
    assert [r.sexe for r in model._rows] == before
