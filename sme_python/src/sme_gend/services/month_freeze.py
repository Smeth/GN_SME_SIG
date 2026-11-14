"""Option C — un mois clôturé ne bouge plus.

L'historique daté (fiches de position, passations, affectations, diplômes) sert au
parcours de l'agent et à préparer les mois suivants. Le recalcul des lignes des mois
à partir de cet historique ne touche que les mois ouverts : une ligne d'un mois
clôturé n'est jamais réécrite par propagation. Seule la ligne qu'un utilisateur
modifie lui-même (correction d'un mois clôturé par un administrateur) est écrite.

Chaque mois laissé tel quel est noté, pour l'afficher à l'utilisateur au lieu de
corriger en silence.
"""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar

_SKIPPED: ContextVar[list | None] = ContextVar("frozen_months_skipped", default=None)


def closed_period_ids(cur) -> set[int]:
    """Identifiants des périodes SME clôturées."""
    from sme_gend.services.sme_editing_policy import is_statut_ferme

    cur.execute("SELECT id, statut FROM sme_periode")
    return {int(pid) for pid, status in cur.fetchall() if is_statut_ferme(status or "")}


def is_frozen(period_id, closed: set[int], *, carriere_id=None, edited_carriere_id=None) -> bool:
    """Vrai si la ligne appartient à un mois clôturé et n'est pas la ligne modifiée."""
    if period_id is None or int(period_id) not in closed:
        return False
    return edited_carriere_id is None or str(carriere_id) != str(edited_carriere_id)


def note_skipped(month: str | None, component: str) -> None:
    notes = _SKIPPED.get()
    if notes is not None:
        notes.append((month or "?", component))


@contextmanager
def collect_skipped():
    """Recueille les mois clôturés laissés tels quels pendant une saisie."""
    notes: list[tuple[str, str]] = []
    token = _SKIPPED.set(notes)
    try:
        yield notes
    finally:
        _SKIPPED.reset(token)


def skipped_notice(notes) -> str | None:
    """Phrase courte pour la barre d'état, ou None si rien n'a été laissé."""
    months = sorted({month for month, _ in notes})
    if not months:
        return None
    shown = ", ".join(months[:4]) + ("…" if len(months) > 4 else "")
    return (f"Historique enregistré. {len(months)} mois clôturé(s) non recalculé(s) "
            f"({shown}) : un mois clôturé ne change plus.")


def drop_frozen_careers(settings, careers):
    """Retire d'une liste (carriere_id, agent_id) les lignes des mois clôturés."""
    careers = list(careers)
    if not careers:
        return careers
    from sme_gend.repositories.mysql_connection import MySQLConnection

    frozen: set[int] = set()
    with MySQLConnection(settings).connect(read_only=True) as conn:
        with conn.cursor() as cur:
            closed = closed_period_ids(cur)
            if not closed:
                return careers
            ids = [int(cid) for cid, _ in careers]
            for start in range(0, len(ids), 500):
                chunk = ids[start:start + 500]
                cur.execute("SELECT c.id, p.annee_mois, c.sme_periode_id FROM carriere_situation c "
                            "JOIN sme_periode p ON p.id = c.sme_periode_id WHERE c.id IN ("
                            + ",".join(["%s"] * len(chunk)) + ")", tuple(chunk))
                for cid, month, period in cur.fetchall():
                    if period is not None and int(period) in closed:
                        frozen.add(int(cid))
                        note_skipped(str(month), "maintenance")
    return [(cid, aid) for cid, aid in careers if int(cid) not in frozen]
