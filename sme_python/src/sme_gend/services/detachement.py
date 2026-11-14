"""Détachement : une seule fiche, alignée sur la table Access ``TabDetachement``.

Stockage : ``agent_position_event`` (position « Détaché »)
  DateDet  → date_debut
  Autorite → autorite            (sigle de l'organisme d'accueil)
  Lieu     → lieu                (ville)
  RefNds   → reference_decision

Comme dans Access, un agent détaché a aussi, sur sa ligne du mois,
Padmin = « Détaché », Structure = « DETACHE » et SubArme = sigle de l'organisme.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from sme_gend.repositories.mysql_connection import MySQLConnection
from sme_gend.services.access_date_parse import parse_access_date

DETACHE = "Détaché"
STRUCTURE_DETACHE = "DETACHE"


@dataclass(frozen=True)
class DetachementFiche:
    date_detachement: date
    autorite: str
    lieu: str | None = None
    reference: str | None = None

    def validated(self) -> "DetachementFiche":
        day = parse_access_date(self.date_detachement)
        autorite = (self.autorite or "").strip()
        if day is None or not autorite:
            raise ValueError("La date du détachement et l'organisme d'accueil sont obligatoires.")
        return DetachementFiche(day, autorite, (self.lieu or "").strip() or None,
                                (self.reference or "").strip() or None)


def write_detachment(settings, row, fiche: DetachementFiche, *, baseline: str | None = None) -> None:
    """Ligne du mois (Détaché / DETACHE / SubArme = organisme) et fiche datée.

    S'exécute dans la transaction de l'appelant. La ligne passe par l'enregistrement
    ordinaire de la liste (droits d'un opérateur d'Edition SME, affectation tracée).
    """
    from contextlib import nullcontext
    from dataclasses import replace

    from sme_gend.services.agent_dossier_service import AgentDossierService
    from sme_gend.services.personnel_service import PersonnelService
    from sme_gend.services.temporal_events import POSITION_SCOPE, position_edit, record_position

    fiche = fiche.validated()
    personnel = PersonnelService(settings)
    current = personnel.get_by_id(row.id)
    if current is None:
        raise ValueError("Ligne du mois introuvable. Actualisez la liste.")
    target = replace(current, position_admin=DETACHE, structure=STRUCTURE_DETACHE,
                     subdivision_arme=fiche.autorite, fonction=None)
    aid = AgentDossierService(settings).agent_id_for_row(current)
    # Une seule portée de position : celle de l'appelant si elle existe (sinon le
    # changement serait enregistré deux fois, une fois daté et une fois au 1er du mois).
    scope = nullcontext() if POSITION_SCOPE.get() is not None else position_edit(settings, current)
    with scope:
        if target != current:
            personnel.update_personnel(current, target, edit_motif="Détachement")
        record_position(settings, aid, DETACHE, fiche.date_detachement, reference=fiche.reference,
                        baseline=baseline or current.position_admin or "Présent",
                        lieu=fiche.lieu, autorite=fiche.autorite, replace_reference=False)


def _agent_id(cur, legacy_id):
    cur.execute("SELECT id FROM agent WHERE legacy_access_id=%s UNION ALL "
                "SELECT canonical_agent_id FROM agent_identity_alias WHERE alias_legacy_id=%s LIMIT 1",
                (legacy_id, legacy_id))
    found = cur.fetchone()
    return int(found[0]) if found else None


def detachement_for_month(settings, legacy_id, month) -> DetachementFiche | None:
    """Fiche détachement en vigueur dans le mois consulté."""
    from sme_gend.config.liste_generale_scope import reference_date_for_mois

    reference_day = reference_date_for_mois(month)
    with MySQLConnection(settings).connect(read_only=True) as conn:
        with conn.cursor() as cur:
            aid = _agent_id(cur, legacy_id)
            if aid is None:
                return None
            cur.execute(
                """SELECT date_debut, autorite, lieu, reference_decision FROM agent_position_event
                   WHERE agent_id=%s AND position_admin=%s AND date_debut<=%s
                     AND (date_fin IS NULL OR date_fin>=%s)
                     AND (reference_decision IS NULL OR reference_decision NOT LIKE 'sgi:auto:%%')
                   ORDER BY date_debut DESC, id DESC LIMIT 1""",
                (aid, DETACHE, reference_day, reference_day))
            found = cur.fetchone()
    if not found:
        return None
    return DetachementFiche(parse_access_date(found[0]), found[1] or "", found[2], found[3])


def fiches_by_row_id(settings, rows) -> dict[str, DetachementFiche]:
    """Fiche détachement en vigueur, pour chaque ligne du mois exporté (lecture groupée)."""
    from sme_gend.config.liste_generale_scope import reference_date_for_mois, resolve_export_mois

    rows = list(rows)
    month = resolve_export_mois(settings)
    if not rows or not month:
        return {}
    from sme_gend.repositories import mysql_connection

    cutoff = reference_date_for_mois(month)
    out: dict[str, DetachementFiche] = {}
    with mysql_connection.MySQLConnection(settings).connect(read_only=True) as connection:
        with connection.cursor() as cursor:
            for start in range(0, len(rows), 500):
                ids = [row.id for row in rows[start:start + 500]]
                cursor.execute(
                    'SELECT c.id, e.date_debut, e.autorite, e.lieu, e.reference_decision FROM carriere_situation c '
                    'JOIN agent_position_event e ON e.id = ('
                    "SELECT p.id FROM agent_position_event p WHERE p.agent_id = c.agent_id AND p.position_admin = 'Détaché' "
                    "AND (p.reference_decision IS NULL OR p.reference_decision NOT LIKE 'sgi:auto:%%') "
                    'AND p.date_debut <= LEAST(%s, COALESCE(c.date_fin, %s)) '
                    'AND (p.date_fin IS NULL OR p.date_fin >= LEAST(%s, COALESCE(c.date_fin, %s))) '
                    'ORDER BY p.date_debut DESC, p.id DESC LIMIT 1) '
                    'WHERE c.id IN (' + ','.join(['%s'] * len(ids)) + ')',
                    (cutoff, cutoff, cutoff, cutoff, *ids))
                for row_id, day, autorite, lieu, reference in cursor.fetchall():
                    out[str(row_id)] = DetachementFiche(parse_access_date(day), autorite or "", lieu, reference)
    return out


def update_detachement(settings, legacy_id, *, old_date: date, fiche: DetachementFiche) -> None:
    """Modifie la fiche détachement (dossier) et recalcule les positions depuis la date la plus ancienne."""
    from sme_gend.services.personnel_service import _personnel_write
    from sme_gend.services.sensitive_data_policy import assert_may_mutate_dossier_history
    from sme_gend.services.temporal_events import event_period, project_positions

    assert_may_mutate_dossier_history(action="modifier une fiche de détachement")
    fiche = fiche.validated()
    with _personnel_write(settings, reason="dated_position"):
        with MySQLConnection(settings).connect() as conn:
            with conn.cursor() as cur:
                aid = _agent_id(cur, legacy_id)
                if aid is None:
                    raise ValueError("Agent introuvable dans le dossier.")
                cur.execute("""SELECT id FROM agent_position_event
                    WHERE agent_id=%s AND position_admin=%s AND date_debut=%s
                      AND (reference_decision IS NULL OR reference_decision NOT LIKE 'sgi:auto:%%')
                    ORDER BY id DESC LIMIT 1""", (aid, DETACHE, old_date))
                existing = cur.fetchone()
                if not existing:
                    raise ValueError("La fiche de détachement a été modifiée ou supprimée. Actualisez le dossier.")
                event_period(cur, fiche.date_detachement)
                cur.execute("""UPDATE agent_position_event SET date_debut=%s, autorite=%s, lieu=%s,
                    reference_decision=%s, mois_sme=%s WHERE id=%s""",
                    (fiche.date_detachement, fiche.autorite, fiche.lieu, fiche.reference,
                     fiche.date_detachement.strftime("%Y-%m"), existing[0]))
        project_positions(settings, aid, min(old_date, fiche.date_detachement))


def sigle_suggestions(settings) -> list[str]:
    """Sigles d'organismes déjà utilisés (fiches et lignes DETACHE), pour l'aide à la saisie."""
    try:
        with MySQLConnection(settings).connect(read_only=True) as conn:
            with conn.cursor() as cur:
                cur.execute("""SELECT DISTINCT autorite FROM agent_position_event
                    WHERE position_admin=%s AND autorite IS NOT NULL AND autorite<>''
                    UNION SELECT DISTINCT subdivision_arme_libelle FROM carriere_situation
                    WHERE structure_code=%s AND subdivision_arme_libelle IS NOT NULL
                      AND subdivision_arme_libelle<>''""", (DETACHE, STRUCTURE_DETACHE))
                return [str(r[0]).strip() for r in cur.fetchall() if r[0]]
    except Exception:
        return []


def default_detachment_date(settings) -> date | None:
    """Pré-remplissage : 1er jour du mois consulté."""
    try:
        from sme_gend.config.liste_generale_scope import resolve_liste_view_mois
        from sme_gend.services.mysql_import_period import first_day_of_month
        month = resolve_liste_view_mois(settings)
        return first_day_of_month(month) if month else None
    except Exception:
        return None
