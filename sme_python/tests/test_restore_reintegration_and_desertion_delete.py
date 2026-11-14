"""Point 6 : restauration → Gain « Réintégration » ; point 7 : suppression de désertions comptée juste."""
from contextlib import contextmanager
from dataclasses import fields
from datetime import date
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from sme_gend.models.liste_generale import ListeGeneraleRow
from sme_gend.repositories.mysql_agent_repository import (
    REINTEGRATION_MOTIF,
    MySQLAgentRepository,
)


class _Cursor:
    def __init__(self, existing_gain):
        self.existing_gain = existing_gain
        self.executed = []
        self._next = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        self.executed.append((sql, params))
        if "FROM carriere_situation c" in sql:
            self._next = (7, "28775", 13, "2026-10", "MARECHAL DES LOGIS", "ZONIABA SINGA")
        elif "FROM mouvement_effectif" in sql:
            self._next = (1,) if self.existing_gain else None
        else:
            self._next = None

    def fetchone(self):
        return self._next


def _repo(cursor):
    repo = object.__new__(MySQLAgentRepository)
    conn = MagicMock()
    conn.__enter__.return_value = conn
    conn.cursor.return_value = cursor
    repo._connect = lambda **kw: conn
    return repo


def _record(repo, career_id):
    # Contourne le verrou transactionnel (testé ailleurs) pour tester la règle métier.
    return MySQLAgentRepository.record_reintegration_gain.__wrapped__(repo, career_id)


def test_restore_creates_one_reintegration_gain_in_the_restored_month():
    cursor = _Cursor(existing_gain=False)
    assert _record(_repo(cursor), "11385") is True
    inserts = [p for s, p in cursor.executed if "INSERT INTO mouvement_effectif" in s]
    assert len(inserts) == 1
    values = inserts[0]
    assert values[0] == 13 and values[1] == 7               # période restaurée, agent
    assert values[6] == "GAIN" and values[7] == REINTEGRATION_MOTIF
    assert values[8] == "102026"                             # Cdsme du mois restauré
    assert values[10] == date(2026, 10, 31)


def test_no_duplicate_when_reintegration_gain_already_exists():
    cursor = _Cursor(existing_gain=True)
    assert _record(_repo(cursor), "11385") is False
    assert not any("INSERT INTO mouvement_effectif" in s for s, _ in cursor.executed)


def test_service_records_gain_inside_the_restore_transaction(monkeypatch):
    from sme_gend.services import personnel_service as ps
    from sme_gend.services.personnel_deleted_service import DeletedPersonnelStatus

    events = []

    @contextmanager
    def transaction(*a, **kw):
        events.append("begin")
        yield
        events.append("commit")

    row = ListeGeneraleRow(**({f.name: None for f in fields(ListeGeneraleRow)} | {"id": "5", "noms": "AGENT"}))
    repo = MagicMock()
    repo.restore_deleted_row.side_effect = lambda *a, **kw: events.append("restore") or "99"
    repo.fetch_by_id.return_value = row
    repo.record_reintegration_gain.side_effect = lambda cid: events.append(f"gain:{cid}") or True
    monkeypatch.setattr(ps, "_personnel_write", transaction)
    monkeypatch.setattr(ps, "sync_dossier_after_personnel_save", lambda *a: None)
    monkeypatch.setattr(ps.audit_log, "append_personnel_audit", lambda **kw: events.append("audit"))
    monkeypatch.setattr(ps, "_audit_mois_context", lambda *a: None)
    monkeypatch.setattr("sme_gend.services.personnel_deleted_service.assess_deleted_restore",
                        lambda *a: (DeletedPersonnelStatus.RESTORABLE, None))
    monkeypatch.setattr("sme_gend.services.fonction_occupancy.assert_fonction_disponible", lambda *a, **kw: None)
    monkeypatch.setattr("sme_gend.services.auth_context.resolve_write_actor", lambda eb: "admin")
    service = object.__new__(ps.PersonnelService)
    service._settings = SimpleNamespace()
    service._repo = repo
    service.liste_complete = lambda: []
    assert service.restore_deleted_personnel(row, deleted_career_id="5") == "99"
    assert events == ["begin", "restore", "gain:99", "audit", "commit"]
    assert service.last_restore_gain_created is True


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def test_desertion_delete_counts_only_real_deletions(qapp, monkeypatch):
    from sme_gend.ui.views import desertion_view as dv

    infos = []
    monkeypatch.setattr(dv, "confirm_yes_no", lambda *a, **kw: True)
    monkeypatch.setattr(dv.QMessageBox, "information", lambda *a: infos.append(a[2]))
    monkeypatch.setattr(dv.QMessageBox, "warning", lambda *a: infos.append(a[2]))
    rows = [SimpleNamespace(noms=n, satellite_join_key=lambda n=n: n, id=n) for n in ("A", "B", "C")]
    sat = MagicMock()
    sat.delete_desertion.side_effect = lambda key, expected=None: {"A": 1, "B": 0}[key]
    reloads = []
    view = SimpleNamespace(
        _check_can_edit=lambda: True, _checked={"A", "B", "C"},
        _details={"A": object(), "B": object()},  # C : ligne sans fiche
        _rows_all=rows, _rows_history=[], _row_key=lambda r: r.id, _sat=sat,
        _view_data=MagicMock(), _reload_lists_async=lambda: reloads.append(True),
    )
    dv.DesertionView._delete_checked_fiches(view)
    assert sat.delete_desertion.call_count == 2           # C n'a pas de fiche : pas d'appel
    assert infos[-1].startswith("1 fiche(s) supprimée(s).")
    assert "B : fiche d'un autre mois" in infos[-1] and "C : aucune fiche" in infos[-1]
    view._view_data.mark_stale.assert_called_once()
    assert reloads == [True]                               # relecture depuis la base
