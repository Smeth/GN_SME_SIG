"""Fiches datées des positions sans registre spécialisé."""
from sme_gend.repositories.mysql_connection import MySQLConnection
from functools import wraps
from datetime import date


def _atomic_position(method):
    @wraps(method)
    def write(settings,*args,**kwargs):
        from sme_gend.services.personnel_service import _personnel_write
        with _personnel_write(settings,reason='dated_position'):
            return method(settings,*args,**kwargs)
    return write

POSITION_LABELS = {
    "détaché": "Détaché", "inst mise route": "Inst Mise Route",
    "punis": "Punis", "prison ma": "Prison MA",
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS agent_position_event (
 id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
 agent_id BIGINT NOT NULL,
 position_admin VARCHAR(100) NOT NULL,
 date_debut DATE NOT NULL,
 date_fin DATE NULL,
 lieu VARCHAR(255) NULL,
 autorite VARCHAR(255) NULL,
 reference_decision VARCHAR(255) NULL,
 observation TEXT NULL,
 mois_sme VARCHAR(7) NULL,
 import_lot_id BIGINT NULL,
 INDEX idx_position_agent (agent_id),
 CONSTRAINT fk_position_event_agent FOREIGN KEY (agent_id) REFERENCES agent(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
"""


def apply_position_event_schema(settings):
    with MySQLConnection(settings).connect() as conn:
        with conn.cursor() as cur:
            cur.execute(SCHEMA)


@_atomic_position
def add_position_event(settings, legacy_id, *, position_admin, date_debut,
                       date_fin, lieu, reference_decision, observation, mois_sme, autorite=None):
    from sme_gend.repositories.mysql_common import BaseMySQLRepository
    from sme_gend.services.sensitive_data_policy import assert_may_add_dated_event
    assert_may_add_dated_event(action="ajouter une fiche de position administrative")
    if position_admin not in POSITION_LABELS.values():
        raise ValueError("Position administrative non prise en charge.")
    if date_fin is not None:
        # La position court jusqu'au prochain changement saisi : une date de fin
        # était demandée puis ignorée à la création. Le champ a été retiré.
        raise ValueError("Une position administrative n’a pas de date de fin dans cette fiche.")
    if not date_debut or (date_fin and date_fin < date_debut):
        raise ValueError("Dates de position administrative invalides.")
    repo = BaseMySQLRepository(settings)
    with repo._connect() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM agent WHERE legacy_access_id = %s UNION ALL SELECT canonical_agent_id FROM agent_identity_alias WHERE alias_legacy_id=%s LIMIT 1", (legacy_id, legacy_id))
            agent = cur.fetchone()
            if not agent:
                raise ValueError("Agent introuvable dans le dossier.")
            from sme_gend.services.temporal_events import event_period
            event_period(cur,date_debut)
            if date_fin:event_period(cur,date_fin)
            from sme_gend.services.temporal_events import POSITION_SCOPE,record_position,project_positions
            scope=POSITION_SCOPE.get()
            baseline=scope.before.position_admin if scope and scope.before else 'Présent'
            # One dated event is the source of truth, whether it was entered from
            # Edition SME or from the detail form. position_edit suppresses the
            # plain-position fallback while the same transaction projects it.
            month = mois_sme
            if not month:
                from sme_gend.config.liste_generale_scope import resolve_liste_view_mois
                month = resolve_liste_view_mois(settings)
            if not month:
                raise ValueError("Un mois SME est nécessaire pour dater le détachement.")
            from sme_gend.services.mysql_import_period import first_day_of_month
            start = date_debut if scope is not None else first_day_of_month(month)
            cur.execute("""INSERT INTO agent_position_event
                (agent_id, position_admin, date_debut, date_fin, lieu, autorite,
                 reference_decision, observation, mois_sme)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                (agent[0], position_admin, start, None, lieu, autorite,
                 reference_decision, observation, start.strftime('%Y-%m')))
            event_id = cur.lastrowid
            from sme_gend.services.temporal_events import _resolve_position
            position_id = _resolve_position(cur, position_admin)
            if scope is None:
                cur.execute("""UPDATE carriere_situation SET position_admin_libelle=%s,position_admin_id=%s
                    WHERE agent_id=%s AND sme_periode_id IN
                      (SELECT id FROM sme_periode WHERE TRIM(REPLACE(annee_mois,'-','')) IN (%s,%s))""",
                    (position_admin, position_id, agent[0], month.replace('-', ''), month[5:] + month[:4]))
            else:
                record_position(settings, agent[0], position_admin, start, None,
                                reference=f'sgi:auto:position:{event_id}', baseline=baseline or 'Présent',
                                automatic_return=False, project=False)
                project_positions(settings, agent[0], start)
                # A dated projection can legitimately skip a career row when its
                # SME period is outside the event projection's selected period set.
                # The row being edited is authoritative for this transaction; set
                # both the label and FK so the list query cannot keep showing the
                # stale referenced position.
                cur.execute("""UPDATE carriere_situation
                    SET position_admin_libelle=%s, position_admin_id=%s
                    WHERE id=%s AND agent_id=%s""",
                    (position_admin, position_id, int(scope.before.id), agent[0]))
                # MySQL compte les lignes *modifiées* : 0 est normal quand la projection
                # ci-dessus a déjà écrit cette position. Seule une ligne absente est une erreur.
                if cur.rowcount == 0:
                    cur.execute("SELECT 1 FROM carriere_situation WHERE id=%s AND agent_id=%s",
                                (int(scope.before.id), agent[0]))
                    if cur.fetchone() is None:
                        raise ValueError("La ligne de carrière modifiée n'a pas été retrouvée pour le mois consulté.")


def list_position_events(settings, legacy_id):
    """Fiches de position visibles du dossier.

    Colonnes : (position, début, fin, organisme d'accueil, lieu, référence, mois SME).
    Pour un détachement, ce sont les champs Access TabDetachement :
    DateDet, Autorite, Lieu, RefNds.
    """
    from sme_gend.repositories.mysql_common import BaseMySQLRepository
    repo = BaseMySQLRepository(settings)
    with repo._connect(read_only=True) as conn:
        with conn.cursor() as cur:
            cur.execute("""SELECT e.position_admin, e.date_debut, e.date_fin,
                e.autorite, e.lieu, e.reference_decision, e.mois_sme
                FROM agent_position_event e JOIN agent a ON a.id=e.agent_id
                WHERE a.legacy_access_id=%s AND (e.reference_decision IS NULL OR e.reference_decision NOT LIKE 'sgi:auto:%%') ORDER BY e.date_debut DESC, e.id DESC""",
                (legacy_id,))
            return list(cur.fetchall())
