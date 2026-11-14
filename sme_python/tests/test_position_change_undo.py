"""Ctrl+Z d'un changement de position : la fiche datée créée avec lui disparaît aussi."""
from contextlib import contextmanager
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from sme_gend.services import position_change_undo as undo_mod
from sme_gend.services.position_change_undo import PositionState, diff_position_state


def _state(missions=None, events=None, careers=None):
    tables = {t: {} for t in undo_mod.DATED_TABLES}
    tables["agent_mission"] = missions or {}
    tables["agent_position_event"] = events or {}
    careers = careers or {10: ("Présent", 1), 11: ("Présent", 1)}
    return PositionState(7, tables, {cid: value if isinstance(value, dict) else
                                     {"id": cid, "position_admin_libelle": value[0], "position_admin_id": value[1]}
                                     for cid, value in careers.items()})


MISSION = {"id": 5, "agent_id": 7, "date_debut": "2026-11-03", "date_fin": None, "lieu": "Ouaga"}
EVENT = {"id": 9, "agent_id": 7, "position_admin": "Mission", "date_debut": "2026-11-03",
         "reference_decision": "sgi:auto:agent_mission:5"}
OLD_EVENT = {"id": 3, "agent_id": 7, "position_admin": "Punis", "date_debut": "2026-09-01",
             "reference_decision": None}

BEFORE = _state(events={3: OLD_EVENT})
AFTER = _state(missions={5: MISSION},
               events={3: {**OLD_EVENT, "date_fin": "2026-11-02"}, 9: EVENT},
               careers={10: ("Mission", 4), 11: ("Présent", 1)})


def test_diff_lists_every_dated_row_written_by_the_change():
    undo = diff_position_state(BEFORE, AFTER)
    assert undo.touched == {"agent_mission": {5}, "agent_position_event": {3, 9}}
    assert undo.touched_careers == {10}
    assert not undo.empty
    assert diff_position_state(BEFORE, BEFORE).empty


class _FakeDb:
    def __init__(self):
        self.sql = []

    @contextmanager
    def connect(self, *a, **kw):
        cur = MagicMock()
        cur.execute.side_effect = lambda q, p=(): self.sql.append((" ".join(q.split()), tuple(p)))
        conn = MagicMock()
        conn.cursor.return_value.__enter__.return_value = cur
        yield conn


def _patch(monkeypatch, current):
    db = _FakeDb()
    monkeypatch.setattr(undo_mod, "MySQLConnection", lambda settings: db)
    monkeypatch.setattr(undo_mod, "capture_position_state", lambda settings, cid: current)
    monkeypatch.setattr(undo_mod, "_journal", lambda *a: None)
    return db


def test_revert_restores_exact_previous_state(monkeypatch):
    db = _patch(monkeypatch, AFTER)
    undo_mod.revert_position_change(object(), diff_position_state(BEFORE, AFTER), carriere_id=10)
    statements = [q for q, _ in db.sql]
    assert ("DELETE FROM agent_mission WHERE id=%s", (5,)) in db.sql
    assert ("DELETE FROM agent_position_event WHERE id=%s", (9,)) in db.sql
    restore = next(p for q, p in db.sql if q.startswith("UPDATE agent_position_event"))
    assert restore[-1] == 3 and "2026-11-02" not in restore
    assert ("UPDATE carriere_situation SET position_admin_libelle=%s, position_admin_id=%s WHERE id=%s",
            ("Présent", 1, 10)) in db.sql
    # Seules les colonnes réellement changées sont restaurées.
    assert not any("carriere_situation" in q and 11 in p for q, p in db.sql)
    assert len(statements) == 4


def test_revert_reinserts_rows_the_change_removed(monkeypatch):
    before = _state(missions={5: MISSION})
    after = _state()
    db = _patch(monkeypatch, after)
    undo_mod.revert_position_change(object(), diff_position_state(before, after), carriere_id=10)
    query, params = db.sql[0]
    assert query.startswith("INSERT INTO agent_mission (id, agent_id, date_debut, date_fin, lieu)")
    assert params == (5, 7, "2026-11-03", None, "Ouaga")


def test_revert_refuses_when_rows_changed_since(monkeypatch):
    later = _state(missions={5: {**MISSION, "lieu": "Bobo"}}, events=AFTER.tables["agent_position_event"],
                   careers=AFTER.careers)
    db = _patch(monkeypatch, later)
    with pytest.raises(ValueError, match="modifiées depuis"):
        undo_mod.revert_position_change(object(), diff_position_state(BEFORE, AFTER), carriere_id=10)
    assert db.sql == []


def _model_with_entry(position_undo):
    from sme_gend.models.liste_generale import ListeGeneraleRow
    from sme_gend.ui.views.edition_sme_view import _EditionModel

    row = ListeGeneraleRow(id="10", noms="Agent", date_naissance=None, lieu_naissance=None,
        grade="MDL", date_grade=None, date_service=None, ndecision=None,
        matricule_militaire=None, matricule_solde=None, position_admin="Mission",
        fonction=None, subdivision_arme=None, diplome=None, date_obtention=None,
        structure="BR", obs=None, ordre_tri=None, presseance=None, access_join_id="42")
    model = SimpleNamespace(_settings=SimpleNamespace(mysql_view_mois="2026-11"), _personnel=SimpleNamespace(get_by_id=lambda rid: row),
                            _repo=None)
    entry = SimpleNamespace(history_undo=position_undo)
    return model, entry, row, replace(row, position_admin="Présent")


def test_model_undo_uses_snapshot_instead_of_plain_save(monkeypatch):
    import sme_gend.services.audit_log as audit_log
    import sme_gend.services.personnel_service as ps
    from sme_gend.ui.views.edition_sme_view import _EditionModel

    model, entry, row, reverted = _model_with_entry(diff_position_state(BEFORE, AFTER))
    reverts, audits = [], []
    monkeypatch.setattr(undo_mod, "revert_position_change",
                        lambda settings, undo, carriere_id: reverts.append(carriere_id))
    monkeypatch.setattr(ps, "_personnel_write", lambda settings: contextmanager(lambda: (yield))())
    monkeypatch.setattr(audit_log, "append_personnel_audit", lambda **kw: audits.append(kw))
    monkeypatch.setattr("sme_gend.services.sensitive_data_policy.assert_may_edit_personnel", lambda: None)
    monkeypatch.setattr("sme_gend.services.agent_dossier_sync.validate_monthly_history_edit", lambda a, b: None)
    model._persist_update = MagicMock()
    _EditionModel._persist_undo(model, entry, row, reverted)
    assert reverts == ["10"]
    model._persist_update.assert_not_called()
    assert audits and audits[0]["changes"]["position_admin"]
    assert entry.history_undo is None


def test_model_undo_without_snapshot_keeps_plain_save():
    from sme_gend.ui.views.edition_sme_view import _EditionModel

    model, entry, row, reverted = _model_with_entry(None)
    model._persist_update = MagicMock()
    _EditionModel._persist_undo(model, entry, row, reverted)
    model._persist_update.assert_called_once_with(row, reverted)
