"""Option C : contrôle des écarts mois ouvert / historique daté (rien n'est corrigé en silence)."""
from contextlib import contextmanager
from datetime import date
from types import SimpleNamespace

import pytest

from sme_gend.services import month_projection as mp


def _patch(monkeypatch, *, closed, changes):
    @contextmanager
    def connect(*a, **kw):
        yield SimpleNamespace(cursor=lambda: SimpleNamespace(__enter__=lambda s: s, __exit__=lambda *a: False))

    class _Cur:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    class _Conn:
        def cursor(self):
            return _Cur()

    @contextmanager
    def conn_ctx(*a, **kw):
        yield _Conn()

    monkeypatch.setattr(mp, "MySQLConnection", lambda settings: SimpleNamespace(connect=conn_ctx))
    monkeypatch.setattr("sme_gend.services.month_period_scope.month_period_ids", lambda cur, month: [9])
    monkeypatch.setattr("sme_gend.services.month_freeze.closed_period_ids", lambda cur: closed)
    rows = [{"id": 11, "agent_id": 7, "annee_mois": "2026-10", "legacy_access_id": "A7",
             "position_admin_libelle": "Présent", "structure_code": "U1", "structure_id": 1,
             "grade_libelle": "MDL", "date_grade": date(2019, 6, 1)}]
    monkeypatch.setattr(mp, "_records", lambda cur, sql, params=(): rows)
    calls = []
    monkeypatch.setattr(mp, "_project_rows", lambda settings, r, comp, **kw: calls.append(kw) or changes)
    return calls


def test_gaps_are_listed_per_field_without_writing(monkeypatch):
    calls = _patch(monkeypatch, closed=set(), changes=[
        (11, {"position_admin_libelle": "Détaché", "position_admin_id": 3,
              "structure_code": "DETACHE", "structure_id": 5})])
    gaps = mp.compare_month_with_history(object(), "2026-10")
    assert calls == [{"dry_run": True}]                      # simulation : aucune écriture
    assert [(g["label"], g["current"], g["expected"]) for g in gaps] == [
        ("Position", "Présent", "Détaché"), ("Structure", "U1", "DETACHE")]
    assert all(g["carriere_id"] == 11 and g["legacy_id"] == "A7" for g in gaps)


def test_closed_month_is_refused(monkeypatch):
    _patch(monkeypatch, closed={9}, changes=[])
    with pytest.raises(ValueError, match="clôturé"):
        mp.compare_month_with_history(object(), "2026-10")


def test_dialog_returns_only_checked_gaps():
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    from sme_gend.ui.history_gap_dialog import HistoryGapDialog
    QApplication.instance() or QApplication([])
    gaps = [{"carriere_id": 11, "legacy_id": "A7", "label": "Grade", "current": "MDL", "expected": "ADC",
             "values": {}},
            {"carriere_id": 12, "legacy_id": "A8", "label": "Structure", "current": "U1", "expected": "U2",
             "values": {}}]
    dialog = HistoryGapDialog(None, month="2026-10", gaps=gaps, names={"11": "AGENT A"}, can_edit=True)
    assert dialog._table.item(0, 1).text() == "AGENT A" and dialog._table.item(1, 1).text() == "A8"
    dialog._table.item(1, 0).setCheckState(Qt.CheckState.Checked)
    assert dialog.checked_gaps() == [gaps[1]]
    locked = HistoryGapDialog(None, month="2026-10", gaps=gaps, names={}, can_edit=False)
    assert not locked._btn_align.isEnabled()
