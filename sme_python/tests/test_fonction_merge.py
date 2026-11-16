"""Fonctions : fusion des doublons et renommage, sans réécrire les mois clôturés (option C)."""
from contextlib import contextmanager, nullcontext
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from sme_gend.models.fonction_ref import FonctionRefRow
from sme_gend.repositories import mysql_bundle_repositories as module
from sme_gend.ui.fonction_merge_dialog import FonctionMergeDialog, merge_plan_text, variant_key


class _Cursor:
    """Curseur simulé : compte les lignes encore portées par un doublon après la fusion."""

    def __init__(self, remaining):
        self.sql = []
        self.remaining = remaining
        self.rowcount = 0
        self._result = None

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql, params=()):
        self.sql.append((" ".join(sql.split()), tuple(params)))
        self.rowcount = 2 if sql.lstrip().startswith(("UPDATE", "INSERT")) else 1
        if "SELECT COUNT(*) FROM carriere_situation WHERE fonction_id=%s OR fonction_libelle=%s" in " ".join(sql.split()):
            self._result = (self.remaining.get(params[1], 0),)
        else:
            self._result = (0,)

    def fetchone(self):
        return self._result


def _repo(monkeypatch, cursor, closed=frozenset({4})):
    repo = module.MySQLFonctionsRepository.__new__(module.MySQLFonctionsRepository)
    repo._settings = object()

    @contextmanager
    def connect(*a, **kw):
        yield SimpleNamespace(cursor=lambda: cursor)

    repo._connect = connect
    monkeypatch.setattr(module, "shared_reference_write", lambda *a: nullcontext())
    monkeypatch.setattr(module, "require_reference_token", lambda *a: "rev")
    monkeypatch.setattr(module, "check_reference_target", lambda *a: None)
    monkeypatch.setattr(module, "mark_reference_write", lambda *a: None)
    monkeypatch.setattr("sme_gend.services.month_freeze.closed_period_ids", lambda cur: set(closed))
    monkeypatch.setattr("sme_gend.services.business_audit.record_business_action", MagicMock())
    return repo


def test_merge_moves_open_months_and_keeps_a_duplicate_still_used_by_a_closed_month(monkeypatch):
    cur = _Cursor(remaining={"CHEF_SEC": 3, "CHEF-SEC": 0})
    repo = _repo(monkeypatch, cur)
    target = FonctionRefRow(1, "CHEF SEC")
    report = repo.merge([FonctionRefRow(2, "CHEF_SEC"), FonctionRefRow(3, "CHEF-SEC")], target)
    updates = [(q, p) for q, p in cur.sql if q.startswith("UPDATE carriere_situation")]
    assert len(updates) == 2
    assert all("sme_periode_id NOT IN (%s)" in q and p[-1] == 4 for q, p in updates)   # mois clôturé exclu
    assert updates[0][1][:4] == (1, "CHEF SEC", 2, "CHEF_SEC")
    assert report["kept"] == ["CHEF_SEC"] and report["deleted"] == ["CHEF-SEC"]
    deletes = [p for q, p in cur.sql if q.startswith("DELETE FROM ref_fonction WHERE")]
    assert deletes == [(3,)]                                       # seul le doublon libéré est retiré
    assert any(q.startswith("INSERT IGNORE INTO ref_fonction_structure") for q, _ in cur.sql)


def test_merge_refuses_when_only_the_kept_function_is_chosen(monkeypatch):
    repo = _repo(monkeypatch, _Cursor({}))
    with pytest.raises(ValueError, match="au moins une"):
        repo.merge([FonctionRefRow(1, "CHEF SEC")], FonctionRefRow(1, "CHEF SEC"))


def test_merge_rechecks_the_confirmed_impact(monkeypatch):
    repo = _repo(monkeypatch, _Cursor({}))
    from sme_gend.repositories.reference_write_guard import ReferenceConflictError
    with pytest.raises(ReferenceConflictError, match="périmètre"):
        repo.merge([FonctionRefRow(2, "CHEF_SEC")], FonctionRefRow(1, "CHEF SEC"), expected_impact=(99, 0, 0))


def test_rename_leaves_closed_months_untouched(monkeypatch):
    cur = _Cursor({})
    repo = _repo(monkeypatch, cur)
    repo.update(1, "OLD", "NEW", expected=FonctionRefRow(1, "OLD"))
    career = [(q, p) for q, p in cur.sql if q.startswith("UPDATE carriere_situation")]
    assert len(career) == 2 and all("NOT IN (%s)" in q and p[-1] == 4 for q, p in career)
    assert any(q.startswith("UPDATE agent_affectation") for q, _ in cur.sql)


def test_rename_impact_counts_closed_months_apart(monkeypatch):
    cur = _Cursor({"OLD": 10})
    repo = _repo(monkeypatch, cur)
    # mois ouverts : 0 (simulé) ; toutes périodes : 10 → 10 lignes figées non modifiées
    assert repo.rename_impact("OLD", 1) == (0, 0, 10)


def test_variant_key_groups_spelling_variants_only():
    assert variant_key("CHEF_DPJ-PA") == variant_key("chef dpj/pa") == variant_key("CHEF DPJ/PA")
    assert variant_key("CDS RENS") != variant_key("CDS RENS ADJ")


def test_merge_dialog_lists_close_variants_first_and_returns_checked_sources():
    QApplication.instance() or QApplication([])
    rows = [FonctionRefRow(1, "CHEF SEC"), FonctionRefRow(2, "ADJOINT"), FonctionRefRow(3, "CHEF_SEC")]
    dlg = FonctionMergeDialog(None, rows, {1: 4, 3: 1}, target=rows[0])
    assert dlg.target().id == 1
    first = dlg._list.item(0)
    assert first.text().startswith("CHEF_SEC") and "variante proche" in first.text()
    assert dlg.sources() == []                                     # rien n'est coché d'office
    first.setCheckState(Qt.CheckState.Checked)
    assert [r.id for r in dlg.sources()] == [3]
    text = merge_plan_text(dlg.target(), dlg.sources(), (5, 2, 3))
    assert "5 situation(s)" in text and "mois clôturés" in text
    dlg.deleteLater()
