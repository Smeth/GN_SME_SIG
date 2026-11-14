"""Lignes du module Congés : agents en position de congé et leur fiche congé."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from sme_gend.config.settings import Settings
from sme_gend.models.agent_evenement import AgentCongeRow
from sme_gend.models.liste_generale import ListeGeneraleRow
from sme_gend.services.access_date_parse import parse_access_date
from sme_gend.services.agent_conge_service import padmin_to_conge_type


def _is_conge_padmin_row(r: ListeGeneraleRow) -> bool:
    return padmin_to_conge_type(r.position_admin) is not None


def reference_date_for_conges(settings: Settings) -> date:
    """Date de référence : aujourd'hui (mois actif) ou dernier jour du mois consulté."""
    from sme_gend.config.liste_generale_scope import resolve_export_mois
    from sme_gend.services.mysql_import_period import last_day_of_month

    ym = (resolve_export_mois(settings) or "").strip()
    today = date.today()
    if not ym:
        return today
    try:
        y_s, m_s = ym.split("-", 1)
        y, m = int(y_s), int(m_s)
    except (ValueError, TypeError):
        return today
    if y == today.year and m == today.month:
        return today
    end = last_day_of_month(ym)
    return end if end is not None else today


def parse_row_date(text: str | None) -> date | None:
    if not (text or "").strip():
        return None
    d = parse_access_date(text)
    if d is not None:
        return d
    try:
        return date.fromisoformat(str(text).strip()[:10])
    except ValueError:
        return None


def elapsed_days_since_debut(conge: AgentCongeRow | None, ref: date) -> int | None:
    if conge is None or not conge.date_debut:
        return None
    debut = parse_row_date(conge.date_debut)
    if debut is None or debut > ref:
        return None
    return (ref - debut).days


@dataclass(frozen=True, slots=True)
class CongeMovementRow:
    liste: ListeGeneraleRow
    conge: AgentCongeRow | None
    elapsed_days: int | None


def _conge_for(row: ListeGeneraleRow, conges_by_legacy: dict[str, AgentCongeRow]) -> AgentCongeRow | None:
    key = (row.satellite_join_key() or row.id or "").strip()
    conge = conges_by_legacy.get(key)
    if conge is None and row.id:
        conge = conges_by_legacy.get(row.id)
    return conge


def build_conge_movement_rows(
    liste_rows: list[ListeGeneraleRow],
    conges_by_legacy: dict[str, AgentCongeRow],
    settings: Settings,
) -> list[CongeMovementRow]:
    ref = reference_date_for_conges(settings)
    out: list[CongeMovementRow] = []
    for r in liste_rows:
        if not _is_conge_padmin_row(r):
            continue
        conge = _conge_for(r, conges_by_legacy)
        out.append(CongeMovementRow(r, conge, elapsed_days_since_debut(conge, ref) if conge else None))
    return out


def build_conge_history_rows(
    liste_rows: list[ListeGeneraleRow],
    conges_by_legacy: dict[str, AgentCongeRow],
    settings: Settings,
) -> list[CongeMovementRow]:
    """Congés enregistrés (agent_conge) alors que le padmin n'est plus CongéAdmin."""
    ref = reference_date_for_conges(settings)
    active_keys = {
        (r.satellite_join_key() or r.id or "").strip()
        for r in liste_rows
        if _is_conge_padmin_row(r)
    }
    out: list[CongeMovementRow] = []
    for r in liste_rows:
        if _is_conge_padmin_row(r):
            continue
        key = (r.satellite_join_key() or r.id or "").strip()
        if not key or key in active_keys:
            continue
        conge = _conge_for(r, conges_by_legacy)
        if conge is None:
            continue
        out.append(CongeMovementRow(r, conge, elapsed_days_since_debut(conge, ref)))
    return out


__all__ = [
    "CongeMovementRow",
    "build_conge_history_rows",
    "build_conge_movement_rows",
    "elapsed_days_since_debut",
    "parse_row_date",
    "reference_date_for_conges",
]
