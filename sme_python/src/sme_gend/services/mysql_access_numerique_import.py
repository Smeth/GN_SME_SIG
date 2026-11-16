"""Import Access → tables agent-centrées (sans tab_mission / tab_malade / …)."""

from __future__ import annotations

from sme_gend.models.personnel_identity import stage_source_access_id

import re
from datetime import date, datetime
from typing import Any, Callable

from sme_gend.services.access_date_parse import parse_access_date
from sme_gend.services.mysql_import_period import first_day_of_month, last_day_of_month


def _norm_id(v: Any) -> str:
    if v is None:
        return ""
    return str(v).strip()


def _str_or_empty(v: Any) -> str | None:
    if v is None:
        return None
    s = str(v).strip()
    return s or None


def _agent_id(cur: Any, legacy: str) -> int | None:
    leg = _norm_id(legacy)
    if not leg:
        return None
    cur.execute("SELECT id FROM agent WHERE legacy_access_id = %s UNION ALL SELECT canonical_agent_id FROM agent_identity_alias WHERE alias_legacy_id=%s LIMIT 1", (leg, leg))
    row = cur.fetchone()
    return int(row[0]) if row else None


MOUVEMENT_MOTIF_MAX = 64
MOUVEMENT_OBSERV_MAX = 256
MOUVEMENT_TYPE_MAX = 64

_KNOWN_MOTIF_PREFIXES = (
    "DECES",
    "DÉCÈS",
    "AJOUT",
    "RETRAITE",
    "DEMISSION",
    "RADIATION",
    "MUTATION",
    "NOMINATION",
    "DISPONIBILITE",
    "LIMITE D'AGE",
    "LIMITE D AGE",
)


def _truncate_field(value: str | None, max_len: int) -> str | None:
    if value is None:
        return None
    s = str(value).strip()
    if not s:
        return None
    return s if len(s) <= max_len else s[:max_len]


def _motif_code_from_observ(observ: str | None, default: str) -> str:
    """Code court pour ``motif`` (VARCHAR 64) — le détail reste dans ``observ``."""
    obs = (observ or "").strip().upper()
    if not obs:
        return default
    obs_norm = obs.replace("É", "E").replace("È", "E")
    for code in _KNOWN_MOTIF_PREFIXES:
        c = code.replace("É", "E").replace("È", "E")
        if obs_norm.startswith(c) or c in obs_norm:
            return _truncate_field(c, MOUVEMENT_MOTIF_MAX) or default
    return _truncate_field(obs_norm, MOUVEMENT_MOTIF_MAX) or default


def _normalize_mouvement(objet: str | None, observ: str | None) -> tuple[str | None, str | None]:
    o = (objet or "").strip().upper()
    if o == "GAIN":
        return "GAIN", _motif_code_from_observ(observ, "AJOUT")
    if o == "PERTE":
        return "PERTE", _motif_code_from_observ(observ, "DECES")
    cat = _truncate_field(o or None, 16)
    motif = _motif_code_from_observ(observ, "")
    return cat, motif if motif else None


def _clamp_mouvement_payload(
    *,
    objet: str | None,
    observ: str | None,
    grade: str | None,
    nom: str | None,
    cdsme: str | None,
    leg: str | None,
) -> tuple[str | None, str | None, str | None, str | None, str | None, str | None, str | None, str | None]:
    cat, motif = _normalize_mouvement(objet, observ)
    return (
        _truncate_field(leg, 256),
        _truncate_field(grade, 256),
        _truncate_field(nom, 512),
        _truncate_field(objet, MOUVEMENT_TYPE_MAX),
        cat,
        motif,
        _truncate_field(observ, MOUVEMENT_OBSERV_MAX),
        _truncate_field(cdsme, 32),
    )


def _clear_satellite_for_import(
    cur: Any,
    table: str,
    *,
    sme_periode_id: int | None,
    replace_all: bool,
) -> None:
    """Efface les lignes de la période importée — jamais toute la table.

    ``replace_all`` (import du mois courant) faisait auparavant un ``DELETE FROM
    {table}`` sans condition : chaque resynchronisation du mois courant effaçait
    l'historique complet de TOUS les mois pour cette table (perte de données
    silencieuse). ``replace_all`` est conservé dans la signature pour ne pas casser
    les appelants, mais n'a plus d'effet destructeur — la portée est toujours
    limitée à ``sme_periode_id``.
    """
    if sme_periode_id is not None:
        # Uniquement les lignes d'un import : une fiche saisie (sans lot) est conservée.
        cur.execute(
            f"DELETE FROM {table} WHERE sme_periode_id = %s AND import_lot_id IS NOT NULL",
            (sme_periode_id,),
        )


_MANUAL_ROW_TABLES = frozenset({"agent_mission", "agent_malade", "agent_desertion", "parcours_stage"})


def _has_manual_entry(cur: Any, table: str, agent_id: int, sme_periode_id: int | None,
                      import_lot_id: int | None, type_stage_code: str | None = None) -> bool:
    """Une fiche saisie dans l'application (sans lot d'import) existe-t-elle ce mois-ci ?

    « Conserver les saisies » : la ligne Access de cet agent n'est alors pas importée,
    sinon elle écraserait la saisie (même clé) ou créerait un doublon. Sans lot d'import,
    saisie et import ne se distinguent pas : aucune ligne n'est alors écartée.
    """
    if sme_periode_id is None or import_lot_id is None or table not in _MANUAL_ROW_TABLES:
        return False
    sql = f"SELECT 1 FROM {table} WHERE agent_id=%s AND sme_periode_id=%s AND import_lot_id IS NULL"
    params: list[Any] = [agent_id, sme_periode_id]
    if type_stage_code is not None:
        sql += " AND type_stage_code=%s"
        params.append(type_stage_code)
    cur.execute(sql + " LIMIT 1", tuple(params))
    return cur.fetchone() is not None


def import_missions_from_access(
    cur: Any,
    pull: Callable[[str], tuple[list[tuple[Any, ...]], str | None]],
    *,
    sme_periode_id: int | None,
    import_lot_id: int | None,
    replace_all: bool,
) -> int:
    _clear_satellite_for_import(cur, "agent_mission", sme_periode_id=sme_periode_id, replace_all=replace_all)
    from sme_gend.services.mysql_satellite_upsert import upsert_agent_mission

    rows, _ = pull("SELECT ID, Nature, LieuMission, Refnds, DateDepart FROM TabMission")
    n = 0
    for r in rows:
        leg = _norm_id(r[0])
        aid = _agent_id(cur, leg)
        if not aid or _has_manual_entry(cur, "agent_mission", aid, sme_periode_id, import_lot_id):
            continue
        upsert_agent_mission(
            cur,
            agent_id=aid,
            sme_periode_id=sme_periode_id,
            date_debut=parse_access_date(r[4]),
            date_fin=None,
            nature=_str_or_empty(r[1]),
            lieu=_str_or_empty(r[2]),
            reference=_str_or_empty(r[3]),
            legacy=leg,
            import_lot_id=import_lot_id,
        )
        n += 1
    return n


def import_malades_from_access(
    cur: Any,
    pull: Callable[[str], tuple[list[tuple[Any, ...]], str | None]],
    *,
    sme_periode_id: int | None,
    import_lot_id: int | None,
    replace_all: bool,
) -> int:
    _clear_satellite_for_import(cur, "agent_malade", sme_periode_id=sme_periode_id, replace_all=replace_all)
    from sme_gend.services.mysql_satellite_upsert import upsert_agent_malade

    rows, _ = pull("SELECT ID, DateConstat, Pathologie, Obs FROM TabMalade")
    n = 0
    for r in rows:
        leg = _norm_id(r[0])
        aid = _agent_id(cur, leg)
        if not aid or _has_manual_entry(cur, "agent_malade", aid, sme_periode_id, import_lot_id):
            continue
        d0 = parse_access_date(r[1])  # DateConstat facultative : fiche gardée sans date
        upsert_agent_malade(
            cur,
            agent_id=aid,
            sme_periode_id=sme_periode_id,
            date_debut=d0,
            date_fin=None,
            pathologie=_str_or_empty(r[2]),
            observation=_str_or_empty(r[3]),
            legacy=leg,
            import_lot_id=import_lot_id,
        )
        n += 1
    return n


def import_desertions_from_access(
    cur: Any,
    pull: Callable[[str], tuple[list[tuple[Any, ...]], str | None]],
    *,
    sme_periode_id: int | None,
    import_lot_id: int | None,
    replace_all: bool,
) -> int:
    _clear_satellite_for_import(cur, "agent_desertion", sme_periode_id=sme_periode_id, replace_all=replace_all)
    rows, _ = pull("SELECT ID, DatDesertion FROM TabDeserteur")
    n = 0
    for r in rows:
        leg = _norm_id(r[0])
        aid = _agent_id(cur, leg)
        if not aid or _has_manual_entry(cur, "agent_desertion", aid, sme_periode_id, import_lot_id):
            continue
        dd = parse_access_date(r[1])
        if dd is None:
            continue
        cur.execute(
            """
            INSERT INTO agent_desertion (
              agent_id, sme_periode_id, date_desertion, source_ligne_legacy, import_lot_id
            ) VALUES (%s,%s,%s,%s,%s)
            ON DUPLICATE KEY UPDATE
              date_desertion=VALUES(date_desertion),
              sme_periode_id=COALESCE(VALUES(sme_periode_id), sme_periode_id)
            """,
            (aid, sme_periode_id, dd, leg, import_lot_id),
        )
        n += 1
    return n


def import_punitions_from_access(
    cur: Any,
    pull: Callable[[str], tuple[list[tuple[Any, ...]], str | None]],
    *,
    sme_periode_id: int | None,
) -> int:
    """TabPunition (ID, LieuDeten, motif, Peine) → fiche punition de la carrière du mois.

    À appeler après l'import de la liste générale (les lignes carrière existent).
    Les fiches du mois importé sont d'abord vidées : l'archive Access fait foi.
    """
    if sme_periode_id is None:
        return 0
    rows, err = pull("SELECT ID, LieuDeten, motif, Peine FROM TabPunition")
    if err:
        return 0  # Table absente des anciennes archives : rien à importer.
    # Seules les lignes issues d'un import sont réinitialisées : une ligne créée dans
    # l'application garde la fiche saisie.
    cur.execute(
        "UPDATE carriere_situation SET punition_lieu_detention=NULL, punition_motif=NULL, "
        "punition_peine=NULL WHERE sme_periode_id=%s AND import_lot_id IS NOT NULL",
        (sme_periode_id,),
    )
    n = 0
    for r in rows:
        aid = _agent_id(cur, _norm_id(r[0]))
        if not aid:
            continue
        lieu, motif, peine = _str_or_empty(r[1]), _str_or_empty(r[2]), _str_or_empty(r[3])
        if not (lieu or motif or peine):
            continue
        cur.execute(
            "UPDATE carriere_situation SET punition_lieu_detention=%s, punition_motif=%s, "
            "punition_peine=%s WHERE agent_id=%s AND sme_periode_id=%s",
            (_truncate_field(lieu, 256), motif, _truncate_field(peine, 256), aid, sme_periode_id),
        )
        n += cur.rowcount
    return n


def import_mises_en_route_from_access(
    cur: Any,
    pull: Callable[[str], tuple[list[tuple[Any, ...]], str | None]],
    *,
    sme_periode_id: int | None,
) -> int:
    """TabMiseRoute (ID, OBS) → observation de la fiche « Instance de mise en route » du mois."""
    if sme_periode_id is None:
        return 0
    rows, err = pull("SELECT ID, OBS FROM TabMiseRoute")
    if err:
        return 0  # Table absente des anciennes archives.
    cur.execute(
        "UPDATE carriere_situation SET mise_route_destination=NULL, mise_route_date=NULL, "
        "mise_route_reference=NULL, mise_route_obs=NULL WHERE sme_periode_id=%s "
        "AND import_lot_id IS NOT NULL",
        (sme_periode_id,),
    )
    n = 0
    for r in rows:
        obs = _str_or_empty(r[1])
        aid = _agent_id(cur, _norm_id(r[0])) if obs else None
        if not aid:
            continue
        cur.execute(
            "UPDATE carriere_situation SET mise_route_obs=%s WHERE agent_id=%s AND sme_periode_id=%s",
            (obs, aid, sme_periode_id),
        )
        n += cur.rowcount
    return n


def import_detachements_from_access(
    cur: Any,
    pull: Callable[[str], tuple[list[tuple[Any, ...]], str | None]],
    *,
    mois: str,
    sme_periode_id: int | None,
    import_lot_id: int | None,
) -> int:
    """TabDetachement (ID, Lieu, Autorite, RefNds, DateDet) → fiche détachement datée.

    À appeler après la liste générale. Une fiche par détachement (même date) : chaque
    fichier mensuel répète la même fiche, elle est mise à jour et non dupliquée.
    Une fiche saisie dans l'application n'est jamais écrasée. Un agent qui n'est plus
    détaché dans le mois importé voit sa fiche importée close la veille du mois.
    """
    from datetime import timedelta
    from sme_gend.services.position_codes import position_code

    if sme_periode_id is None:
        return 0
    rows, err = pull("SELECT ID, Lieu, Autorite, RefNds, DateDet FROM TabDetachement")
    if err:
        return 0  # Table absente des anciennes archives.
    first = first_day_of_month(mois)
    cur.execute("SELECT agent_id, position_admin_libelle FROM carriere_situation WHERE sme_periode_id=%s",
                (sme_periode_id,))
    month_position = {int(aid): label for aid, label in cur.fetchall()}
    detached = {aid for aid, label in month_position.items() if position_code(label) == "detache"}
    n = 0
    for r in rows:
        aid = _agent_id(cur, _norm_id(r[0]))
        if not aid or aid not in detached:
            continue  # Fiche Access sans agent détaché dans le mois : ignorée.
        lieu = _truncate_field(_str_or_empty(r[1]), 255)
        autorite = _truncate_field(_str_or_empty(r[2]), 255)
        reference = _truncate_field(_str_or_empty(r[3]), 255)
        start = parse_access_date(r[4])
        if start is None:
            cur.execute(
                "SELECT id, import_lot_id FROM agent_position_event WHERE agent_id=%s "
                "AND position_admin='Détaché' AND date_debut<=%s AND date_fin IS NULL "
                "AND (reference_decision IS NULL OR reference_decision NOT LIKE 'sgi:auto:%%') "
                "ORDER BY date_debut DESC, id DESC LIMIT 1", (aid, last_day_of_month(mois)))
        else:
            cur.execute(
                "SELECT id, import_lot_id FROM agent_position_event WHERE agent_id=%s "
                "AND position_admin='Détaché' AND date_debut=%s "
                "AND (reference_decision IS NULL OR reference_decision NOT LIKE 'sgi:auto:%%') "
                "ORDER BY id DESC LIMIT 1", (aid, start))
        existing = cur.fetchone()
        if existing and existing[1] is None:
            continue  # Fiche saisie dans l'application : elle fait foi.
        if existing:
            cur.execute("UPDATE agent_position_event SET autorite=%s, lieu=%s, reference_decision=%s, "
                        "date_fin=NULL, import_lot_id=%s WHERE id=%s",
                        (autorite, lieu, reference, import_lot_id, existing[0]))
        else:
            day = start or first
            cur.execute(
                "INSERT INTO agent_position_event (agent_id, position_admin, date_debut, date_fin, lieu, "
                "autorite, reference_decision, observation, mois_sme, import_lot_id) "
                "VALUES (%s,'Détaché',%s,NULL,%s,%s,%s,NULL,%s,%s)",
                (aid, day, lieu, autorite, reference, day.strftime("%Y-%m"), import_lot_id))
        n += 1
    # Retour de détachement : la fiche importée d'un agent qui n'est plus détaché ce mois-ci
    # est close, sinon un recalcul de position le referait passer « Détaché ».
    returned = [aid for aid, label in month_position.items() if aid not in detached]
    for start_index in range(0, len(returned), 500):
        chunk = returned[start_index:start_index + 500]
        cur.execute(
            "UPDATE agent_position_event SET date_fin=%s WHERE position_admin='Détaché' "
            "AND import_lot_id IS NOT NULL AND date_fin IS NULL AND date_debut<%s "
            "AND agent_id IN (" + ",".join(["%s"] * len(chunk)) + ")",
            (first - timedelta(days=1), first, *chunk))
    return n


def read_conge_admin_details_from_access(
    pull: Callable[[str], tuple[list[tuple[Any, ...]], str | None]],
) -> dict[str, tuple[str | None, str | None]]:
    """TabCongeAdmin (ID, LieuConge, Observ) → {Id Access: (lieu, observation)}."""
    rows, err = pull("SELECT ID, LieuConge, Observ FROM TabCongeAdmin")
    if err:
        return {}
    out: dict[str, tuple[str | None, str | None]] = {}
    for r in rows:
        leg = _norm_id(r[0])
        lieu, obs = _truncate_field(r[1], 256), _str_or_empty(r[2])
        if leg and (lieu or obs):
            out[leg] = (lieu, obs)
    return out


def _ensure_ref_type_stage_codes(cur: Any) -> None:
    """Codes attendus par l'import Access (FK parcours_stage) — réinsère si table vidée."""
    for code, lib in (
        ("LOCAL", "Stage local"),
        ("EXTERIEUR", "Stage extérieur"),
        ("INTERNE", "Stage interne"),
    ):
        cur.execute(
            """
            INSERT INTO ref_type_stage (code, libelle) VALUES (%s, %s)
            ON DUPLICATE KEY UPDATE libelle = VALUES(libelle)
            """,
            (code, lib),
        )


def stage_dates_for_month(value: Any, debut: Any, fin: Any) -> tuple[Any, Any, str | None]:
    """(d\u00e9but, fin, remarque) d'un texte ``DateDebutFin`` pour le mois [debut, fin].

    Formats lus : voir :mod:`sme_gend.services.stage_period_text`. Une date absente ou
    ambigu\u00eb n'est jamais devin\u00e9e : les bornes du mois restent alors en place, et la
    remarque signale la ligne \u00e0 corriger. Une faute de frappe ne bloque plus l'import
    du mois entier.
    """
    from sme_gend.services.stage_period_text import EMPTY, INVERTED, OK, parse_stage_period

    if isinstance(value, (date, datetime)):
        return parse_access_date(value) or debut, fin, None
    period = parse_stage_period(value, reference=debut)
    if period.status == OK:
        if period.end < debut or period.start > fin:
            return debut, fin, (f"p\u00e9riode {period.start:%d/%m/%Y} \u2013 {period.end:%d/%m/%Y} hors du mois : "
                                "bornes du mois conserv\u00e9es (position et stage \u00e0 v\u00e9rifier)")
        return period.start, period.end, None
    if period.status == INVERTED:
        if period.start > fin:
            return debut, fin, period.note
        return period.start, None, period.note
    if period.status == EMPTY:
        return debut, fin, None
    return debut, fin, f"{period.status} \u2014 {period.note}".rstrip(" \u2014")


def _stage_dates(value: Any, debut: Any, fin: Any) -> tuple[Any, Any]:
    start, end, _note = stage_dates_for_month(value, debut, fin)
    return start, end


def import_stages_from_access(
    cur: Any,
    pull: Callable[[str], tuple[list[tuple[Any, ...]], str | None]],
    *,
    mois: str,
    sme_periode_id: int,
    import_lot_id: int | None,
    warnings: list[str] | None = None,
) -> dict[str, int]:
    _ensure_ref_type_stage_codes(cur)
    to_check: list[str] = []
    debut = first_day_of_month(mois)
    fin = last_day_of_month(mois)
    counts: dict[str, int] = {}
    # Uniquement les stages d'un import : un stage saisi (sans lot) est conservé.
    cur.execute("DELETE FROM parcours_stage WHERE sme_periode_id = %s AND import_lot_id IS NOT NULL",
                (sme_periode_id,))
    for acc_tbl, type_code in (
        ("TabStageLocal", "LOCAL"),
        ("TabStageEx", "EXTERIEUR"),
        ("TabStageInterne", "INTERNE"),
    ):
        rows, _ = pull(f"SELECT ID, Naturestage, LieuStage, DateDebutFin FROM [{acc_tbl}]")
        n = 0
        for r in rows:
            leg = _norm_id(r[0])
            aid = _agent_id(cur, leg)
            if not aid or _has_manual_entry(cur, "parcours_stage", aid, sme_periode_id,
                                            import_lot_id, type_code):
                continue
            stage_debut, stage_fin, note = stage_dates_for_month(r[3], debut, fin)
            if note:
                to_check.append(f"Id {leg} ({acc_tbl}) « {r[3]} » : {note}")
            cur.execute(
                """
                INSERT INTO parcours_stage (
                  agent_id, sme_periode_id, type_stage_code, date_debut, date_fin,
                  lieu, nature_libelle, observation, periode_access, source_ligne_legacy, import_lot_id
                ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                """,
                (
                    aid,
                    sme_periode_id,
                    type_code,
                    stage_debut,
                    stage_fin,
                    _str_or_empty(r[2]),
                    _str_or_empty(r[1]),
                    None,  # observation = note de l'utilisateur, pas la période
                    _truncate_field(_str_or_empty(r[3]), 256),  # texte DateDebutFin d'Access
                    stage_source_access_id(leg),
                    import_lot_id,
                ),
            )
            n += 1
        counts[f"parcours_stage_{type_code.lower()}"] = n
    if to_check and warnings is not None:
        shown = "\n".join(f"  • {line}" for line in to_check[:20])
        more = f"\n  … et {len(to_check) - 20} autre(s)." if len(to_check) > 20 else ""
        warnings.append(f"Stages : {len(to_check)} période(s) à vérifier dans Access (dates non reprises "
                        f"ou incomplètes) :\n{shown}{more}")
    return counts


def _movement_cdsme_import_status(cdsme: object, target_ym: str) -> str:
    """Classe le Cdsme source sans deviner le mois des lignes incomplètes."""
    raw = str(cdsme or "").strip()
    if not raw:
        return "missing"
    if len(raw) != 6 or not raw.isdigit():
        return "invalid"
    month, year = int(raw[:2]), int(raw[2:])
    if not 1 <= month <= 12 or not 2000 <= year <= 2100:
        return "invalid"
    source_ym = f"{year:04d}-{month:02d}"
    return "target" if source_ym == target_ym else "other_month"


def _movement_cdsme_matches_import(cdsme: object, target_ym: str) -> bool:
    """True uniquement si le Cdsme valide correspond au mois importé."""
    return _movement_cdsme_import_status(cdsme, target_ym) == "target"


def import_mouvements_from_access(
    cur: Any,
    pull: Callable[[str], tuple[list[tuple[Any, ...]], str | None]],
    cache: Any,
    *,
    sme_periode_id: int,
    import_lot_id: int | None,
    mois_import: str,
    replace_all: bool,
    diagnostics: dict[str, int] | None = None,
) -> int:
    """Remplace les mouvements du mois importé à partir de TabGainPerte.

    Les mouvements dont le Cdsme indique un autre mois sont ignorés : un archive
    Access réutilisée comme base pour le mois suivant ne doit pas reporter les
    gains/pertes précédents. Le remplacement SQL reste borné au seul identifiant
    de période importé.
    """
    from sme_gend.models.gain_perte import observ_is_deces
    from sme_gend.services.mysql_import_period import (
        first_day_of_month,
        last_day_of_month,
        normalize_import_mois,
    )

    ym_import = normalize_import_mois(mois_import)
    rows, _ = pull("SELECT ID, Grade, nom, Objet, Cdsme, Observ FROM TabGainPerte")

    statuses = [_movement_cdsme_import_status(row[4], ym_import) for row in rows]
    missing = sum(status == "missing" for status in statuses)
    invalid = sum(status == "invalid" for status in statuses)
    other_month = sum(status == "other_month" for status in statuses)
    if diagnostics is not None:
        diagnostics.update({
            "missing_month": missing,
            "invalid_month": invalid,
            "other_month": other_month,
        })
    if missing or invalid:
        raise ValueError(
            "Import Gains & Pertes annulé : le mois SME ne peut pas être déterminé "
            f"pour {missing} ligne(s) sans Cdsme et {invalid} ligne(s) avec Cdsme invalide. "
            "Renseignez le Cdsme au format MMYYYY dans Access puis relancez l’import. "
            "Aucune ligne de mouvement n’a été remplacée."
        )

    prepared: list[tuple[int, int, str, str, str, str, str, str, str, str]] = []
    touched_pids: set[int] = set()
    for (leg, grade, nom, objet, cdsme, observ), status in zip(rows, statuses):
        if status == "other_month":
            continue
        leg_s = _norm_id(leg)
        aid = _agent_id(cur, leg_s)
        if not aid:
            continue
        leg_s, grade_s, nom_s, type_mv, cat, motif, observ_s, cdsme_s = _clamp_mouvement_payload(
            objet=_str_or_empty(objet),
            observ=_str_or_empty(observ),
            grade=_str_or_empty(grade),
            nom=_str_or_empty(nom),
            cdsme=_str_or_empty(cdsme),
            leg=leg_s,
        )
        # Les mouvements sont propres au mois. Le filtre sur le Cdsme source
        # ci-dessus empêche de réaffecter les mouvements des mois précédents.
        from sme_gend.repositories.gain_perte_repository import cdsme_from_mois_ym

        row_ym = ym_import
        pid = sme_periode_id
        derived = cdsme_from_mois_ym(ym_import)
        if derived:
            cdsme_s = derived
        ym_ref = row_ym or ym_import
        if observ_is_deces(observ_s):
            ref_date = first_day_of_month(ym_ref)
        else:
            ref_date = last_day_of_month(ym_ref)
        touched_pids.add(pid)
        prepared.append(
            (pid, aid, leg_s, grade_s, nom_s, type_mv, cat, motif, cdsme_s, observ_s, ref_date)
        )

    if replace_all:
        touched_pids.add(sme_periode_id)
        placeholders = ", ".join(["%s"] * len(touched_pids))
        cur.execute(
            f"DELETE FROM mouvement_effectif WHERE sme_periode_id IN ({placeholders}) AND import_lot_id IS NOT NULL",
            tuple(touched_pids),
        )
    else:
        cur.execute(
            "DELETE FROM mouvement_effectif WHERE sme_periode_id = %s AND import_lot_id IS NOT NULL",
            (sme_periode_id,),
        )

    for pid, aid, leg_s, grade_s, nom_s, type_mv, cat, motif, cdsme_s, observ_s, ref_date in prepared:
        cur.execute(
            """
            INSERT INTO mouvement_effectif (
              sme_periode_id, agent_id, identifiant_ligne, grade_snapshot, nom_snapshot,
              type_mouvement, categorie_mouvement, motif, cdsme_derive, observ,
              date_reference, import_lot_id
            ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
            """,
            (
                pid,
                aid,
                leg_s,
                grade_s,
                nom_s,
                type_mv,
                cat,
                motif,
                cdsme_s,
                observ_s,
                ref_date,
                import_lot_id,
            ),
        )
    return len(prepared)
