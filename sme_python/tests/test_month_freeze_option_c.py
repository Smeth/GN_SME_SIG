"""Option C : le recalcul ne touche jamais un mois clôturé ; Ctrl+Z restaure l'historique."""
from contextlib import contextmanager, nullcontext
from dataclasses import fields
from datetime import date, datetime
from types import SimpleNamespace

import pytest

from sme_gend.models.liste_generale import ListeGeneraleRow
from sme_gend.services import month_freeze


class _Cursor:
    """Base minimale pour project_positions : périodes, lignes, fiches de position."""

    def __init__(self, periods, careers, events):
        self.periods, self.careers, self.events = periods, careers, events
        self.updates, self._result = [], []

    def execute(self, sql, params=()):
        q = " ".join(sql.split())
        if q.startswith("SELECT id,annee_mois,statut FROM sme_periode"):
            self._result = list(self.periods)
        elif q.startswith("SELECT c.id,p.annee_mois,c.date_fin,c.position_admin_libelle"):
            self._result = list(self.careers)
        elif q.startswith("SELECT position_admin,date_debut,date_fin,id,reference_decision"):
            self._result = list(self.events)
        elif q.startswith("SELECT id,libelle FROM ref_position_admin WHERE"):
            self._result = [(1, params[0])]
        elif q.startswith("UPDATE carriere_situation SET position_admin_libelle"):
            self.updates.append(params[2])
        else:
            raise AssertionError(q)

    def fetchall(self):
        return self._result

    def fetchone(self):
        return self._result[0] if self._result else None

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _patch_db(monkeypatch, cursor):
    from sme_gend.services import temporal_events

    class _Conn:
        def cursor(self):
            return cursor

    @contextmanager
    def connect(*a, **kw):
        yield _Conn()

    monkeypatch.setattr(temporal_events, "MySQLConnection", lambda settings: SimpleNamespace(connect=connect))
    monkeypatch.setattr("sme_gend.services.temporal_projection_audit.log_temporal_projection", lambda *a: None)


PERIODS = [(1, "2026-08", "Clôturé"), (2, "2026-09", "Clôturé"), (3, "2026-10", "Ouvert")]
CAREERS = [(11, "2026-08", None, "Présent"), (12, "2026-09", None, "Présent"), (13, "2026-10", None, "Présent")]
EVENTS = [("Détaché", date(2023, 7, 7), None, 1, "NDS 1")]


def test_dated_position_never_rewrites_closed_months(monkeypatch):
    from sme_gend.services.temporal_events import project_positions
    cursor = _Cursor(PERIODS, CAREERS, EVENTS)
    _patch_db(monkeypatch, cursor)
    with month_freeze.collect_skipped() as notes:
        project_positions(object(), 7, date(2023, 7, 7))
    assert cursor.updates == [13]                      # seul octobre (ouvert) est recalculé
    assert sorted({m for m, _ in notes}) == ["2026-08", "2026-09"]
    assert "2 mois clôturé(s) non recalculé(s)" in month_freeze.skipped_notice(notes)


def test_line_being_edited_in_a_closed_month_is_still_written(monkeypatch):
    from sme_gend.services.temporal_events import POSITION_SCOPE, project_positions
    cursor = _Cursor(PERIODS, CAREERS, EVENTS)
    _patch_db(monkeypatch, cursor)
    edited = SimpleNamespace(id="12", position_admin="Présent")
    token = POSITION_SCOPE.set(SimpleNamespace(before=edited, handled=False))
    try:
        project_positions(object(), 7, date(2023, 7, 7))
    finally:
        POSITION_SCOPE.reset(token)
    assert cursor.updates == [12, 13]                  # la correction admin de septembre passe


def test_batch_projection_drops_closed_month_lines(monkeypatch):
    rows = {(21, "2026-09", 2), (22, "2026-10", 3)}

    class _Cur(_Cursor):
        def execute(self, sql, params=()):
            q = " ".join(sql.split())
            if q.startswith("SELECT id, statut FROM sme_periode"):
                self._result = [(1, "Clôturé"), (2, "Clôturé"), (3, "Ouvert")]
            elif q.startswith("SELECT c.id, p.annee_mois, c.sme_periode_id FROM carriere_situation"):
                self._result = [r for r in rows if r[0] in params]
            else:
                raise AssertionError(q)

    cursor = _Cur([], [], [])

    class _Conn:
        def cursor(self):
            return cursor

    @contextmanager
    def connect(*a, **kw):
        yield _Conn()

    monkeypatch.setattr("sme_gend.repositories.mysql_connection.MySQLConnection",
                        lambda settings: SimpleNamespace(connect=connect))
    with month_freeze.collect_skipped() as notes:
        kept = month_freeze.drop_frozen_careers(object(), [(21, 7), (22, 7)])
    assert kept == [(22, 7)] and notes == [("2026-09", "maintenance")]


def _row(**kw):
    values = {f.name: None for f in fields(ListeGeneraleRow)}
    values.update(id="1", noms="AGENT", grade="MDL", date_grade=datetime(2019, 6, 1),
                  position_admin="Présent", structure="U1")
    values.update(kw)
    return ListeGeneraleRow(**values)


def test_grade_change_is_fully_undoable_and_freeze_notice_is_shown(monkeypatch):
    from sme_gend.services.position_change_undo import PositionState
    from sme_gend.ui.views.edition_sme_view import _COL_IDX, _EditionModel
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])

    db = {"row": _row()}
    personnel = SimpleNamespace(update_personnel=lambda b, a: db.update(row=a), get_by_id=lambda rid: db["row"])
    states = iter([PositionState(7, {"agent_passation_grade": {}}, {}),
                   PositionState(7, {"agent_passation_grade": {5: {"id": 5, "grade_libelle": "ADC"}}}, {})])
    monkeypatch.setattr("sme_gend.services.position_change_undo.capture_position_state", lambda s, cid: next(states))
    monkeypatch.setattr("sme_gend.services.personnel_service._personnel_write", lambda *a, **kw: nullcontext())

    def update_with_frozen_months(before, after):
        month_freeze.note_skipped("2026-09", "grade")
        db["row"] = after
    personnel.update_personnel = update_with_frozen_months

    model = _EditionModel()
    model.load([db["row"]], None, [], [], [], [], personnel=personnel, settings=SimpleNamespace(mysql_view_mois="2026-10"))
    model.grade_nomination_prompt = lambda row, old, new: datetime(2026, 10, 15)
    messages = []
    model.save_ok.connect(messages.append)
    assert model.setData(model.index(0, _COL_IDX["grade"]), "ADC")
    assert "mois clôturé" in messages[-1]

    entry = model.peek_undo()
    assert entry is not None and entry.history_undo is not None   # la passation créée sera retirée
    reverts = []
    monkeypatch.setattr("sme_gend.services.position_change_undo.revert_position_change",
                        lambda settings, undo, carriere_id: reverts.append(carriere_id) or db.update(row=_row()))
    monkeypatch.setattr("sme_gend.services.sensitive_data_policy.assert_may_edit_personnel", lambda: None)
    monkeypatch.setattr("sme_gend.services.agent_dossier_sync.validate_monthly_history_edit", lambda a, b: None)
    monkeypatch.setattr("sme_gend.services.audit_log.append_personnel_audit", lambda **kw: None)
    assert model.undo_last().startswith("Annulé")
    assert reverts == ["1"] and model._rows[0].grade == "MDL"
