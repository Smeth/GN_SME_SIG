from __future__ import annotations

from dataclasses import replace
from datetime import date

from sme_gend.models.agent_evenement import AgentCongeRow
from sme_gend.models.liste_generale import ListeGeneraleRow
from sme_gend.services import personnel_situation_context as psc
from sme_gend.services.personnel_situation_context import (
    build_situation_en_cours,
    section_title,
)


def _row(**kwargs) -> ListeGeneraleRow:
    base = ListeGeneraleRow(
        id="1",
        noms="DUPONT Jean",
        date_naissance=None,
        lieu_naissance=None,
        grade="MDL",
        date_grade=None,
        date_service=None,
        ndecision=None,
        matricule_militaire=None,
        matricule_solde=None,
        position_admin="Présent",
        fonction=None,
        subdivision_arme=None,
        diplome=None,
        date_obtention=None,
        structure="U001",
        obs=None,
        ordre_tri=None,
        presseance=None,
    )
    return replace(base, **kwargs) if kwargs else base


def test_section_title() -> None:
    assert section_title() == "SITUATION EN COURS"


def test_present_no_situation_block() -> None:
    assert build_situation_en_cours(_row(), object()) is None


def test_detache_situation_sigle(monkeypatch) -> None:
    from sme_gend.models.detaches_file_config import DetachesFileConfig

    monkeypatch.setattr(
        psc,
        "_build_sec_lookup",
        lambda _s: {"ESC 1": "Escadron 1"},
    )
    monkeypatch.setattr(
        "sme_gend.services.detaches_config_service.DetachesConfigService.load",
        lambda self: DetachesFileConfig(),
    )
    monkeypatch.setattr(
        "sme_gend.services.referentiel_service.ReferentielService.structures",
        lambda self: [],
    )
    monkeypatch.setattr("sme_gend.config.liste_generale_scope.resolve_liste_view_mois", lambda settings: "2026-10")
    from sme_gend.services.detachement import DetachementFiche
    monkeypatch.setattr("sme_gend.services.detachement.detachement_for_month",
                        lambda *a, **kw: DetachementFiche(date(2026, 10, 4), "DGFE", "Brazzaville", "DEC-42"))

    row = _row(
        position_admin="Détaché",
        structure="DETACHE",
        subdivision_arme="ESC 1",
    )
    sit = build_situation_en_cours(row, object())
    assert sit is not None
    assert any(v == "Détaché" for _, v in sit.fields)
    assert any(k == "Sigle (subdivision)" and v == "ESC 1" for k, v in sit.fields)
    # Mêmes informations que la fiche Access TabDetachement.
    assert ("DateDet", "04/10/2026") in sit.fields
    assert ("Autorite", "DGFE") in sit.fields
    assert ("Lieu", "Brazzaville") in sit.fields
    assert ("RefNds", "DEC-42") in sit.fields
    assert not any("observation" in k.casefold() for k, _ in sit.fields)


def test_detachment_situation_does_not_show_technical_reference(monkeypatch):
    from sme_gend.models.detaches_file_config import DetachesFileConfig
    monkeypatch.setattr(psc, "_build_sec_lookup", lambda _s: {})
    monkeypatch.setattr("sme_gend.services.detaches_config_service.DetachesConfigService.load", lambda self: DetachesFileConfig())
    monkeypatch.setattr("sme_gend.services.referentiel_service.ReferentielService.structures", lambda self: [])
    monkeypatch.setattr("sme_gend.config.liste_generale_scope.resolve_liste_view_mois", lambda settings: "2026-10")
    monkeypatch.setattr("sme_gend.services.detachement.detachement_for_month", lambda *a, **kw: None)
    row = _row(position_admin="Détaché", structure="DETACHE", subdivision_arme="DGFE")
    sit = build_situation_en_cours(row, object())
    assert sit is not None
    assert ("RefNds", "—") in sit.fields


def test_mission_structure(monkeypatch) -> None:
    monkeypatch.setattr(psc, "_safe_sat_repo", lambda _s: None)
    monkeypatch.setattr(psc, "_safe_events", lambda _s: None)

    row = _row(position_admin="Mission", access_join_id="LEG-1")
    sit = build_situation_en_cours(row, object())
    assert sit is not None
    assert sit.fields[0] == ("Position administrative", "Mission")
    assert sit.missing_satellite_detail is True


def test_conge_situation_shows_dates_and_overdue_state(monkeypatch) -> None:
    conge = AgentCongeRow(
        type_conge="ADMIN",
        type_label="Congé administratif",
        date_debut="20/02/2026",
        date_fin="25/02/2026",
        quota_jours="6",
        observation=None,
        periode_sme="2026-02",
        source_code="saisie",
        id=1,
    )

    class Events:
        def conges(self, _key):
            return [conge]

    monkeypatch.setattr(psc, "in_detaches_scope", lambda _row: False)
    monkeypatch.setattr(psc, "_safe_events", lambda _settings: Events())
    monkeypatch.setattr(
        "sme_gend.services.conge_movement_rows.reference_date_for_conges",
        lambda _settings: date(2026, 3, 1),
    )

    row = _row(position_admin="CongéAdmin", access_join_id="LEG-1")
    situation = build_situation_en_cours(row, object())

    assert situation is not None
    assert ("Date de début", "20/02/2026") in situation.fields
    assert ("Date de fin prévue", "25/02/2026") in situation.fields
    assert not any(label == "Alerte" for label, _ in situation.fields)  # plus d'alerte congés
    assert situation.missing_satellite_detail is False
