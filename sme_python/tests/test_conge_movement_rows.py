"""Lignes du module Congés (sans alerte de durée ni de fin dépassée)."""

from __future__ import annotations

from dataclasses import fields
from datetime import date
from unittest.mock import MagicMock

import sme_gend.services.conge_movement_rows as mod
from sme_gend.models.agent_evenement import AgentCongeRow
from sme_gend.models.liste_generale import ListeGeneraleRow


def _liste_row(padmin: str = "CongéAdmin") -> ListeGeneraleRow:
    values = {f.name: None for f in fields(ListeGeneraleRow)}
    values.update(id="a1", noms="TEST", grade="GND", position_admin=padmin, structure="U1")
    return ListeGeneraleRow(**values)


def _conge(debut="01/01/2020", fin=None):
    return AgentCongeRow(type_conge="ADMIN", type_label="Congé administratif", date_debut=debut,
                         date_fin=fin, quota_jours=None, observation=None, periode_sme="2026-03",
                         source_code=None, id=1)


def test_rows_list_agents_on_leave_with_elapsed_days_and_no_alert(monkeypatch):
    monkeypatch.setattr(mod, "reference_date_for_conges", lambda _s: date(2026, 2, 15))
    built = mod.build_conge_movement_rows([_liste_row()], {"a1": _conge(fin="25/01/2020")}, MagicMock())
    assert len(built) == 1 and built[0].elapsed_days == (date(2026, 2, 15) - date(2020, 1, 1)).days
    assert not any("alert" in f.name for f in fields(mod.CongeMovementRow))


def test_rows_follow_position_and_history_keeps_former_leaves(monkeypatch):
    monkeypatch.setattr(mod, "reference_date_for_conges", lambda _s: date(2026, 3, 1))
    conge = {"a1": _conge("20/02/2026", "25/02/2026")}
    assert mod.build_conge_movement_rows([_liste_row("Présent")], conge, MagicMock()) == []
    history = mod.build_conge_history_rows([_liste_row("Présent")], conge, MagicMock())
    assert [r.liste.id for r in history] == ["a1"]
