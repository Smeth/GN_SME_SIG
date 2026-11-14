"""Quitter la position « Malade » clôture la fiche maladie ouverte, quel que soit l'écran."""
from dataclasses import fields
from datetime import date

from sme_gend.models.liste_generale import ListeGeneraleRow
from sme_gend.services import agent_dossier_sync
from sme_gend.services.malade_auto_close import malade_end_date


def test_end_date_is_the_day_before_the_new_position():
    assert malade_end_date(date(2026, 9, 3), date(2026, 10, 1)) == date(2026, 9, 30)
    # Maladie commencée dans le mois : jamais une fin avant le début.
    assert malade_end_date(date(2026, 10, 12), date(2026, 10, 1)) == date(2026, 10, 12)
    assert malade_end_date(None, date(2026, 10, 1)) == date(2026, 9, 30)


def _row(position):
    values = {f.name: None for f in fields(ListeGeneraleRow)}
    values.update(id="100", noms="SYNTHETIC", access_join_id="42", position_admin=position)
    return ListeGeneraleRow(**values)


class _Repo:
    def __init__(self, settings):
        pass

    def resolve_agent_id(self, **_kw):
        return 7


def _patch(monkeypatch, closed):
    monkeypatch.setattr(agent_dossier_sync, "MySQLAgentDossierRepository", _Repo)
    monkeypatch.setattr("sme_gend.services.malade_auto_close.close_open_malades",
                        lambda settings, agent_id, start: closed.append((agent_id, start)))
    monkeypatch.setattr("sme_gend.services.temporal_events.plain_position_change", lambda *a, **kw: None)


def test_leaving_malade_closes_the_open_fiche(monkeypatch):
    closed = []
    _patch(monkeypatch, closed)
    settings = type("S", (), {"mysql_view_mois": "2026-10"})()
    agent_dossier_sync.sync_dossier_after_personnel_save(settings, _row("Malade"), _row("Présent"))
    assert closed == [(7, date(2026, 10, 1))]


def test_other_position_changes_do_not_close_anything(monkeypatch):
    closed = []
    _patch(monkeypatch, closed)
    settings = type("S", (), {"mysql_view_mois": "2026-10"})()
    agent_dossier_sync.sync_dossier_after_personnel_save(settings, _row("Présent"), _row("Mission"))
    agent_dossier_sync.sync_dossier_after_personnel_save(settings, _row("Présent"), _row("Malade"))
    assert closed == []
