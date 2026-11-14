"""Clôture automatique des fiches maladie quand l'agent quitte la position « Malade ».

Règle métier : quel que soit l'écran où la position change (Édition SME, fiche
« Modifier », dossier complet, modules, actions groupées), une fiche maladie restée
ouverte (sans date de fin) est clôturée. Sinon l'agent guéri resterait « malade »
dans l'historique de tous les mois suivants.
"""

from __future__ import annotations

from datetime import date, timedelta

from sme_gend.services.access_date_parse import parse_access_date


def malade_end_date(date_debut: date | None, effective_from: date) -> date:
    """Fin de maladie = veille de la nouvelle position (jamais avant le début)."""
    end = effective_from - timedelta(days=1)
    return max(date_debut, end) if date_debut else end


def close_open_malades(settings, agent_id: int, effective_from: date) -> list[tuple[int, date]]:
    """Clôture les fiches maladie ouvertes ayant commencé au plus tard ``effective_from``.

    Clôture aussi la position datée « Malade » liée à chaque fiche. Renvoie
    [(id fiche, date de fin)]. Les fiches déjà terminées ou futures ne sont pas touchées.
    """
    from sme_gend.repositories.mysql_connection import MySQLConnection

    closed: list[tuple[int, date]] = []
    with MySQLConnection(settings).connect() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, date_debut FROM agent_malade WHERE agent_id=%s AND date_fin IS NULL "
                "AND (date_debut IS NULL OR date_debut <= %s) FOR UPDATE",
                (int(agent_id), effective_from),
            )
            for malade_id, start in cur.fetchall():
                end = malade_end_date(parse_access_date(start), effective_from)
                cur.execute("UPDATE agent_malade SET date_fin=%s WHERE id=%s AND date_fin IS NULL",
                            (end, int(malade_id)))
                cur.execute(
                    "UPDATE agent_position_event SET date_fin=%s WHERE agent_id=%s "
                    "AND reference_decision=%s AND date_fin IS NULL",
                    (end, int(agent_id), f"sgi:auto:agent_malade:{int(malade_id)}"),
                )
                closed.append((int(malade_id), end))
    if closed:
        from sme_gend.services.business_audit import record_business_action
        record_business_action(
            settings, action="malade_auto_close", module="malade", entity_id=str(agent_id),
            after={"fiches": [{"id": i, "date_fin": d.isoformat()} for i, d in closed],
                   "motif": "Position « Malade » quittée"},
        )
    return closed
