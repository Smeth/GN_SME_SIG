"""Détails feuilles satellites situation numérique (mission, malade, …)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date


@dataclass(frozen=True, slots=True)
class MissionDetail:
    nature: str | None
    lieu_mission: str | None
    refnds: str | None
    date_depart: str | None
    write_token: tuple[int, int | None, str] | None = field(default=None, compare=False, repr=False)


@dataclass(frozen=True, slots=True)
class MaladeDetail:
    date_constat: str | None
    pathologie: str | None
    obs: str | None
    write_token: tuple[int, int | None, str] | None = field(default=None, compare=False, repr=False)


@dataclass(frozen=True, slots=True)
class DeserteurDetail:
    dat_desertion: str | None
    write_token: tuple[int, int | None, str] | None = field(default=None, compare=False, repr=False)
    reference_dossier: str | None = None


@dataclass(frozen=True, slots=True)
class PunitionDetail:
    """Fiche punition / détention du mois (Access TabPunition), portée par la carrière."""

    lieu_detention: str | None = None
    motif: str | None = None
    peine: str | None = None


@dataclass(frozen=True, slots=True)
class MiseRouteDetail:
    """Fiche « Instance de mise en route » du mois = Access TabMiseRoute : OBS seulement."""

    observation: str | None = None


def mise_route_obs(obs, destination=None, day=None, reference=None) -> str | None:
    """OBS d'Access. Les anciennes saisies Destination / Date / Référence (champs
    retirés) sont reprises dans OBS quand OBS est vide, pour ne rien perdre."""
    from sme_gend.services.access_date_parse import parse_access_date

    def short(value):
        return " ".join(str(value or "").split()) or None

    text = str(obs or "").strip()
    if text:
        return text
    stamp = parse_access_date(day) if day else None
    parts = [f"Destination : {short(destination)}" if short(destination) else None,
             f"Date : {stamp.strftime('%d/%m/%Y')}" if stamp else None,
             f"Réf. : {short(reference)}" if short(reference) else None]
    return " ; ".join(p for p in parts if p) or None


@dataclass(frozen=True, slots=True)
class StageDetail:
    nature_stage: str | None
    lieu_stage: str | None
    date_debut_fin: str | None
    write_token: tuple[int, int | None, str] | None = field(default=None, compare=False, repr=False)
    reference_dossier: str | None = None
    session: str | None = None
