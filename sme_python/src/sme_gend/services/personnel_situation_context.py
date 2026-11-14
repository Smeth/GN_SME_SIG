"""Résumé lecture seule — congé, stage, mission, détachement et maladie."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date

_LOG = logging.getLogger(__name__)

from sme_gend.config.settings import Settings
from sme_gend.models.agent_evenement import AgentCongeRow, AgentMissionRow, AgentStageRow
from sme_gend.models.liste_generale import ListeGeneraleRow
from sme_gend.models.numerique_satellite import MaladeDetail, MissionDetail, StageDetail
from sme_gend.repositories.numerique_satellite_repository import NumeriqueSatelliteRepository
from sme_gend.services.agent_dossier_events_service import AgentDossierEventsService
from sme_gend.services.detaches_preview_service import _build_sec_lookup
from sme_gend.services.detaches_service import (
    designation_bloc_excel,
    designation_detachement,
    in_detaches_scope,
    sigle_ou_subdivision,
)
from sme_gend.services.detaches_config_service import DetachesConfigService
from sme_gend.services.padmin_satellite import SatelliteKind, satellite_kind


@dataclass(frozen=True, slots=True)
class SituationEnCours:
    """Bloc synthèse dossier — champs affichés en lecture seule."""

    fields: list[tuple[str, str]]
    missing_satellite_detail: bool = False


_SECTION_TITLE = "SITUATION EN COURS"

_STAGE_TYPE_LABEL = {
    "LOCAL": "Stage local",
    "EXTERIEUR": "Stage extérieur",
    "INTERNE": "Stage interne",
}

_KIND_LABEL: dict[SatelliteKind, str] = {
    "malade": "Malade",
    "mission": "Mission",
    "stage_local": "Stage local",
    "stage_ex": "Stage extérieur",
    "stage_interne": "Stage interne",
}

_STAGE_KIND_TO_CODE: dict[str, str] = {
    "stage_local": "LOCAL",
    "stage_ex": "EXTERIEUR",
    "stage_interne": "INTERNE",
}


def _disp(val: str | None) -> str:
    s = (val or "").strip()
    return s if s else "—"


def _stage_loader(sat: NumeriqueSatelliteRepository, kind: SatelliteKind):
    if kind == "stage_local":
        return sat.load_stages_loc
    if kind == "stage_ex":
        return sat.load_stages_ex
    return sat.load_stages_internal


def _stage_from_dossier(
    rows: list[AgentStageRow],
    kind: SatelliteKind,
) -> AgentStageRow | None:
    code = _STAGE_KIND_TO_CODE.get(kind, "")
    for s in rows:
        if (s.type_stage or "").upper() == code:
            return s
    return rows[0] if rows else None


def _mission_from_dossier(rows: list[AgentMissionRow]) -> AgentMissionRow | None:
    return rows[0] if rows else None


def _has_stage_detail(d: StageDetail | None) -> bool:
    if d is None:
        return False
    return any(
        (d.nature_stage or "").strip()
        or (d.lieu_stage or "").strip()
        or (d.date_debut_fin or "").strip()
    )


def _has_mission_detail(d: MissionDetail | None) -> bool:
    if d is None:
        return False
    return any(
        (d.nature or "").strip()
        or (d.lieu_mission or "").strip()
        or (d.refnds or "").strip()
        or (d.date_depart or "").strip()
    )


def _has_malade_detail(d: MaladeDetail | None) -> bool:
    if d is None:
        return False
    return any(
        (d.pathologie or "").strip()
        or (d.date_constat or "").strip()
        or (d.obs or "").strip()
    )


def build_situation_en_cours(
    row: ListeGeneraleRow,
    settings: Settings,
) -> SituationEnCours | None:
    """
    Champs pour la carte « Situation en cours » (dossier → Synthèse).

    Le périmètre détaché est prioritaire : la structure DETACHE peut rester
    renseignée pendant une mission ou un stage temporaire.
    """
    if in_detaches_scope(row):
        return _build_detache_situation(row, settings)
    from sme_gend.services.agent_conge_service import padmin_to_conge_type

    conge_type = padmin_to_conge_type(row.position_admin)
    if conge_type is not None:
        return _build_conge_situation(row, settings, conge_type)
    kind = satellite_kind(row.position_admin)
    if kind is not None:
        return _build_satellite_situation(row, settings, kind)
    if satellite_kind(row.position_admin) is None:
        from sme_gend.services.position_codes import position_code
        code = position_code(row.position_admin)
        if code == "detache":
            return _build_detache_situation(row, settings)
        if code in ("punis", "prison_ma", "inst_mr"):
            return _build_carriere_fiche_situation(row, settings, punis=code != "inst_mr")
    return None


def _build_carriere_fiche_situation(row: ListeGeneraleRow, settings: Settings, *, punis: bool) -> SituationEnCours:
    """Fiche du mois Punis (lieu, motif, peine) ou Instance de mise en route — même fiche que les modules."""
    fields: list[tuple[str, str]] = [("Position administrative", _disp(row.position_admin))]
    sat = _safe_sat_repo(settings)
    carriere_id = str(row.id or "").strip()
    fiche = None
    if sat is not None and carriere_id.isdigit():
        try:
            loaded = sat.load_punitions([carriere_id]) if punis else sat.load_mises_en_route([carriere_id])
            fiche = loaded.get(carriere_id)
        except Exception:
            _LOG.debug("Fiche du mois indisponible pour la synthèse", exc_info=True)
    module = "Malades & punis" if punis else "Instance de mise en route"
    if punis:
        values = [("Lieu de détention", fiche.lieu_detention if fiche else None),
                  ("Motif", fiche.motif if fiche else None),
                  ("Peine", fiche.peine if fiche else None)]
    else:
        day = fiche.date_mise_route.strftime("%d/%m/%Y") if fiche and fiche.date_mise_route else None
        values = [("Destination", fiche.destination if fiche else None),
                  ("Date de mise en route", day),
                  ("Référence", fiche.reference if fiche else None),
                  ("Observation", fiche.observation if fiche else None)]
    if not any(v for _label, v in values):
        fields.append(("Détail", f"Fiche non renseignée — à compléter dans le module « {module} »."))
        return SituationEnCours(fields=fields, missing_satellite_detail=True)
    fields.extend((label, _disp(v)) for label, v in values)
    return SituationEnCours(fields=fields, missing_satellite_detail=False)


def section_title() -> str:
    return _SECTION_TITLE


def _safe_sat_repo(settings: Settings) -> NumeriqueSatelliteRepository | None:
    try:
        return NumeriqueSatelliteRepository(settings)
    except Exception:
        _LOG.debug("Satellites indisponibles pour la synthèse dossier", exc_info=True)
        return None


def _safe_events(settings: Settings) -> AgentDossierEventsService | None:
    try:
        return AgentDossierEventsService(settings)
    except Exception:
        _LOG.debug("Événements dossier indisponibles pour la synthèse", exc_info=True)
        return None


def _conge_for_position(
    rows: list[AgentCongeRow],
    conge_type: str,
    reference_date: date,
) -> AgentCongeRow | None:
    from sme_gend.services.conge_movement_rows import parse_row_date as _parse_row_date

    candidates = []
    for conge in rows:
        if conge.type_conge != conge_type:
            continue
        debut = _parse_row_date(conge.date_debut)
        if debut is not None and debut <= reference_date:
            candidates.append((debut, conge))
    if not candidates:
        return None
    ongoing = [
        item
        for item in candidates
        if (fin := _parse_row_date(item[1].date_fin)) is None or fin >= reference_date
    ]
    return max(ongoing or candidates, key=lambda item: item[0])[1]


def _build_conge_situation(
    row: ListeGeneraleRow,
    settings: Settings,
    conge_type: str,
) -> SituationEnCours:
    from sme_gend.services.agent_conge_service import CONGE_TYPE_LABELS
    from sme_gend.services.conge_movement_rows import reference_date_for_conges

    join_key = str(row.satellite_join_key() or "").strip()
    reference_date = reference_date_for_conges(settings)
    fields: list[tuple[str, str]] = [
        ("Position administrative", _disp(row.position_admin)),
        ("Type de congé", CONGE_TYPE_LABELS.get(conge_type, conge_type)),
    ]
    events = _safe_events(settings)
    conge = None
    if events and join_key:
        try:
            conge = _conge_for_position(
                events.conges(join_key),
                conge_type,
                reference_date,
            )
        except Exception:
            _LOG.debug("Lecture congé indisponible pour la synthèse", exc_info=True)
    if conge is None:
        fields.append(
            ("Détail", "Période de congé introuvable — vérifier l’onglet « Dossier complet »."),
        )
        return SituationEnCours(fields=fields, missing_satellite_detail=True)

    fields.extend(
        [
            ("Date de début", _disp(conge.date_debut)),
            ("Date de fin prévue", _disp(conge.date_fin)),
            ("Durée prévue (jours)", _disp(conge.quota_jours)),
        ]
    )
    return SituationEnCours(fields=fields, missing_satellite_detail=False)


def _build_satellite_situation(
    row: ListeGeneraleRow,
    settings: Settings,
    kind: SatelliteKind,
) -> SituationEnCours:
    join_key = str(row.satellite_join_key() or "").strip()
    sat = _safe_sat_repo(settings)
    events = _safe_events(settings)
    label = _KIND_LABEL.get(kind, kind)
    fields: list[tuple[str, str]] = [("Position administrative", label)]
    missing = False

    if kind == "mission":
        detail = None
        if sat and join_key:
            try:
                detail = sat.load_missions(legacy_id=join_key).get(join_key)
            except Exception:
                _LOG.debug("Lecture mission satellite", exc_info=True)
        if not _has_mission_detail(detail) and join_key and events:
            dossier = _mission_from_dossier(events.missions(join_key))
            if dossier:
                fields.extend(
                    [
                        ("Nature de la mission", _disp(dossier.nature)),
                        ("Lieu", _disp(dossier.lieu)),
                        ("Réf. NDS", _disp(dossier.reference_dossier)),
                        ("Date de départ", _disp(dossier.date_debut)),
                    ]
                )
                if dossier.periode_sme:
                    fields.append(("Mois SME", _disp(dossier.periode_sme)))
            else:
                missing = True
        elif detail:
            fields.extend(
                [
                    ("Nature de la mission", _disp(detail.nature)),
                    ("Lieu", _disp(detail.lieu_mission)),
                    ("Réf. NDS", _disp(detail.refnds)),
                    ("Date de départ", _disp(detail.date_depart)),
                ]
            )
        else:
            missing = True

    elif kind in ("stage_local", "stage_ex", "stage_interne"):
        detail = None
        if sat and join_key:
            try:
                detail = _stage_loader(sat, kind)(legacy_id=join_key).get(join_key)
            except Exception:
                _LOG.debug("Lecture stage satellite", exc_info=True)
        type_label = label
        if not _has_stage_detail(detail) and join_key and events:
            dossier = _stage_from_dossier(events.stages(join_key), kind)
            if dossier:
                type_label = _STAGE_TYPE_LABEL.get(
                    (dossier.type_stage or "").upper(),
                    dossier.type_stage or label,
                )
                dates = " — ".join(
                    p for p in (_disp(dossier.date_debut), _disp(dossier.date_fin)) if p != "—"
                ) or "—"
                fields[0] = ("Position administrative", type_label)
                fields.extend(
                    [
                        ("Nature du stage", _disp(dossier.nature)),
                        ("Lieu", _disp(dossier.lieu)),
                        ("Dates", dates),
                    ]
                )
                if (dossier.observation or "").strip():
                    fields.append(("Détail / observation", _disp(dossier.observation)))
                if dossier.periode_sme:
                    fields.append(("Mois SME", _disp(dossier.periode_sme)))
            else:
                missing = True
        elif detail:
            fields.extend(
                [
                    ("Nature du stage", _disp(detail.nature_stage)),
                    ("Lieu", _disp(detail.lieu_stage)),
                    ("Dates", _disp(detail.date_debut_fin)),
                ]
            )
        else:
            missing = True

    elif kind == "malade":
        detail = None
        if sat and join_key:
            try:
                detail = sat.load_malades(legacy_id=join_key).get(join_key)
            except Exception:
                _LOG.debug("Lecture malade satellite", exc_info=True)
        if not _has_malade_detail(detail) and join_key and events:
            malades = events.malades(join_key)
            if malades:
                m = malades[0]
                fields.extend(
                    [
                        ("Date constat", _disp(m.date_debut)),
                        ("Pathologie", _disp(m.pathologie)),
                    ]
                )
                if (m.observation or "").strip():
                    fields.append(("Observation", _disp(m.observation)))
            else:
                missing = True
        elif detail:
            fields.extend(
                [
                    ("Date constat", _disp(detail.date_constat)),
                    ("Pathologie", _disp(detail.pathologie)),
                ]
            )
            if (detail.obs or "").strip():
                fields.append(("Observation", _disp(detail.obs)))
        else:
            missing = True

    if missing:
        fields.append(
            (
                "Détail",
                "Non renseigné en base pour ce mois — vérifier l’import Access "
                "(tables satellites) ou compléter l’onglet « Dossier complet ».",
            )
        )

    return SituationEnCours(fields=fields, missing_satellite_detail=missing)


def _build_detache_situation(row: ListeGeneraleRow, settings: Settings) -> SituationEnCours:
    lookup = _build_sec_lookup(settings)
    sigle = sigle_ou_subdivision(row)
    from sme_gend.models.detaches_file_config import DetachesFileConfig

    cfg: DetachesFileConfig
    try:
        cfg = DetachesConfigService(settings).load()
    except Exception:
        _LOG.debug("Config détachés indisponible", exc_info=True)
        cfg = DetachesFileConfig()
    bloc = designation_bloc_excel(cfg, sigle)
    unite = designation_detachement(row, lookup)

    from sme_gend.services.structure_label_format import format_structure_display
    from sme_gend.services.referentiel_service import ReferentielService

    structures = []
    try:
        structures = ReferentielService(settings).structures()
    except Exception:
        _LOG.debug("Référentiel structures indisponible", exc_info=True)

    struct_orig = format_structure_display(row.structure, structures) or _disp(row.structure)

    from sme_gend.config.liste_generale_scope import resolve_liste_view_mois
    from sme_gend.services.detachement import detachement_for_month
    month = resolve_liste_view_mois(settings)
    fiche = None
    if month:
        try:
            fiche = detachement_for_month(settings, row.satellite_join_key(), month)
        except Exception:
            _LOG.debug("Lecture de la fiche détachement indisponible", exc_info=True)

    # Mêmes informations que la fiche Access TabDetachement.
    fields: list[tuple[str, str]] = [
        ("Position administrative", "Détaché"),
        ("DateDet", _disp(fiche.date_detachement.strftime("%d/%m/%Y")
                          if fiche and fiche.date_detachement else None)),
        ("Autorite", _disp(fiche.autorite if fiche else None)),
        ("Lieu", _disp(fiche.lieu if fiche else None)),
        ("RefNds", _disp(fiche.reference if fiche else None)),
        ("Sigle (subdivision)", _disp(sigle)),
        ("Unité de détachement", unite),
        ("Structure (liste générale)", struct_orig),
    ]
    if bloc:
        fields.append(("Bloc export détachés", bloc))
    from sme_gend.services.detaches_service import detache_ecart_remarque

    rem = detache_ecart_remarque(row)
    if rem and not fiche:
        fields.append(("Contrôle", rem))
    return SituationEnCours(fields=fields, missing_satellite_detail=False)
