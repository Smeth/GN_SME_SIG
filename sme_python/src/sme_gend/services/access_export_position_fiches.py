"""Export Access des fiches portées par la position du mois.

Règle des fichiers Access : une ligne par agent dans la position correspondante.

| Position du mois   | Table Access    | Colonnes                                   |
|--------------------|-----------------|--------------------------------------------|
| CongéAdmin         | TabCongeAdmin   | ID, LieuConge, Observ                      |
| Punis (Prison MA)  | TabPunition     | ID, LieuDeten, motif, Peine                |
| Inst Mise Route    | TabMiseRoute    | ID, OBS                                    |
| Détaché            | TabDetachement  | ID, Lieu, Autorite, RefNds, DateDet        |

Avant, ces tables n'étaient pas écrites : le fichier exporté gardait les fiches
d'un ancien mois du modèle. Les colonnes de rattachement de TabDetachement
(secu, secd, Desig*, PriOutD) restent vides : l'application ne connaît pas les
sigles d'organisme du référentiel Access.
"""
from __future__ import annotations

from typing import Any

TABLES = ("TabCongeAdmin", "TabPunition", "TabMiseRoute", "TabDetachement")

_KINDS = {
    "conge_admin": "TabCongeAdmin",
    "punis": "TabPunition",
    "prison_ma": "TabPunition",
    "inst_mr": "TabMiseRoute",
    "detache": "TabDetachement",
}


def _text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text[:255] or None


def _day(value: Any) -> str | None:
    """Date au format des colonnes texte Access : jj/mm/aaaa."""
    from sme_gend.services.access_date_parse import parse_access_date

    day = parse_access_date(value)
    return day.strftime("%d/%m/%Y") if day else None


def _in(ids) -> str:
    return ",".join(["%s"] * len(ids))


def _conges(mcur, agent_ids, periode_id, month_end) -> dict[int, tuple]:
    """Fiche congé du mois par agent : celle de la période, sinon la dernière commencée."""
    out: dict[int, tuple] = {}
    for start in range(0, len(agent_ids), 500):
        chunk = agent_ids[start:start + 500]
        mcur.execute(
            "SELECT agent_id, lieu, observation, sme_periode_id, date_debut, id FROM agent_conge "
            f"WHERE agent_id IN ({_in(chunk)}) AND (sme_periode_id = %s OR date_debut IS NULL OR date_debut <= %s) "
            "ORDER BY agent_id, (sme_periode_id = %s) DESC, date_debut DESC, id DESC",
            (*chunk, periode_id, month_end, periode_id))
        for aid, lieu, obs, *_ in mcur.fetchall():
            out.setdefault(int(aid), (lieu, obs))
    return out


def _carriere_fiches(mcur, carriere_ids) -> dict[str, tuple]:
    out: dict[str, tuple] = {}
    for start in range(0, len(carriere_ids), 500):
        chunk = carriere_ids[start:start + 500]
        mcur.execute(
            "SELECT id, punition_lieu_detention, punition_motif, punition_peine, mise_route_obs, "
            "mise_route_destination, mise_route_date, mise_route_reference "
            f"FROM carriere_situation WHERE id IN ({_in(chunk)})", tuple(chunk))
        for cid, *values in mcur.fetchall():
            out[str(cid)] = tuple(values)
    return out


def _detachements(mcur, agent_ids, month_end) -> dict[int, tuple]:
    """Fiche détachement en vigueur à la fin du mois (hors fiches techniques)."""
    out: dict[int, tuple] = {}
    for start in range(0, len(agent_ids), 500):
        chunk = agent_ids[start:start + 500]
        mcur.execute(
            "SELECT agent_id, date_debut, autorite, lieu, reference_decision FROM agent_position_event "
            f"WHERE agent_id IN ({_in(chunk)}) AND position_admin = 'Détaché' AND date_debut <= %s "
            "AND (date_fin IS NULL OR date_fin >= %s) "
            "AND (reference_decision IS NULL OR reference_decision NOT LIKE 'sgi:auto:%%') "
            "ORDER BY agent_id, date_debut DESC, id DESC",
            (*chunk, month_end, month_end))
        for aid, *values in mcur.fetchall():
            out.setdefault(int(aid), tuple(values))
    return out


def _mise_route_obs(values: tuple | None) -> str | None:
    """OBS d'Access ; sans observation, la fiche saisie (destination, date, réf.) y est résumée."""
    if not values:
        return None
    obs, destination, day, reference = values[3], values[4], values[5], values[6]
    if _text(obs):
        return _text(obs)
    parts = [f"Destination : {destination}" if _text(destination) else None,
             f"Date : {_day(day)}" if _day(day) else None,
             f"Réf. : {reference}" if _text(reference) else None]
    return _text(" ; ".join(p for p in parts if p))


def write_position_fiches(acur, mcur, *, liste_rows, id_map, ym: str, periode_id: int) -> dict[str, int]:
    """Écrit les 4 tables pour les agents exportés dans ListeGenerale (une ligne par agent)."""
    from sme_gend.services.mysql_import_period import last_day_of_month
    from sme_gend.services.position_codes import position_code

    counts = {table: 0 for table in TABLES}
    targets = []
    for item in liste_rows:
        table = _KINDS.get(position_code(item.row.position_admin))
        kid = id_map.get(int(item.agent_id)) or _text(getattr(item, "access_id", None)) \
            or _text(item.row.access_join_id)
        if table and kid:
            targets.append((table, kid, item))
    if not targets:
        return counts
    month_end = last_day_of_month(ym)
    agents = sorted({int(item.agent_id) for table, _, item in targets if table in ("TabCongeAdmin", "TabDetachement")})
    careers = sorted({int(item.row.id) for table, _, item in targets
                      if table in ("TabPunition", "TabMiseRoute") and str(item.row.id).isdigit()})
    conges = _conges(mcur, agents, periode_id, month_end) if agents else {}
    detachements = _detachements(mcur, agents, month_end) if agents else {}
    fiches = _carriere_fiches(mcur, careers) if careers else {}
    seen = set()
    for table, kid, item in targets:
        if (table, kid) in seen:
            continue  # Une seule ligne par agent et par table, comme dans Access.
        seen.add((table, kid))
        aid = int(item.agent_id)
        if table == "TabCongeAdmin":
            lieu, obs = conges.get(aid, (None, None))
            acur.execute("INSERT INTO TabCongeAdmin (ID, LieuConge, Observ) VALUES (?,?,?)",
                         (kid, _text(lieu), _text(obs)))
        elif table == "TabPunition":
            values = fiches.get(str(item.row.id)) or (None,) * 7
            acur.execute("INSERT INTO TabPunition (ID, LieuDeten, motif, Peine) VALUES (?,?,?,?)",
                         (kid, _text(values[0]), _text(values[1]), _text(values[2])))
        elif table == "TabMiseRoute":
            acur.execute("INSERT INTO TabMiseRoute (ID, OBS) VALUES (?,?)",
                         (kid, _mise_route_obs(fiches.get(str(item.row.id)))))
        else:
            day, autorite, lieu, reference = detachements.get(aid, (None, None, None, None))
            acur.execute("INSERT INTO TabDetachement (ID, Lieu, Autorite, RefNds, DateDet) VALUES (?,?,?,?,?)",
                         (kid, _text(lieu), _text(autorite) or _text(item.row.subdivision_arme),
                          _text(reference), _day(day)))
        counts[table] += 1
    return counts
