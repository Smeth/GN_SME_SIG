"""Optional monthly movements after a separately committed personnel action."""
from dataclasses import dataclass, field


@dataclass
class FollowupMovementResult:
    added: int = 0
    existing: int = 0
    errors: list[str] = field(default_factory=list)


def record_followup_movements(settings, rows, *, category, month, reason, report=lambda message: None):
    from sme_gend.services.action_permissions import assert_any_permission
    from sme_gend.services.sme_month_closure import canonical_sme_mois_yyyy_mm
    from sme_gend.services.shared_reference_write import shared_data_write
    from sme_gend.repositories.mysql_connection import MySQLConnection
    from sme_gend.repositories.write_guard import lock_agent
    from sme_gend.repositories.gain_perte_write_guard import require_period_open
    from sme_gend.repositories.gain_perte_repository import GainPerteRepository, cdsme_from_mois_ym
    from sme_gend.models.gain_perte import GainPerteRow

    assert_any_permission('effectifs.edition')
    month = canonical_sme_mois_yyyy_mm(month or '')
    reason = (reason or '').strip()
    if category not in ('GAIN', 'PERTE') or not month or not reason:
        raise ValueError('Le mouvement, le mois et le motif sont obligatoires.')
    repository = GainPerteRepository(settings)
    result = FollowupMovementResult()
    for number, row in enumerate(rows, 1):
        report(f'Enregistrement du mouvement {number} / {len(rows)}')
        try:
            assert_any_permission('effectifs.edition')
            existing = False
            with shared_data_write(settings, reason='gain_perte', mois=month):
                with MySQLConnection(settings).connect() as connection:
                    with connection.cursor() as cursor:
                        pid = require_period_open(cursor, month)
                        aid = lock_agent(settings, carriere_id=row.id)
                        if aid is None:
                            raise ValueError('Agent introuvable. Actualisez la liste.')
                        cursor.execute('SELECT legacy_access_id FROM agent WHERE id=%s', (aid,))
                        identity = cursor.fetchone()
                        if not identity or not identity[0]:
                            raise ValueError('Identifiant stable de l’agent indisponible.')
                        legacy = str(identity[0])
                        cursor.execute('SELECT id FROM mouvement_effectif '
                            'WHERE agent_id=%s AND sme_periode_id=%s '
                            'AND UPPER(TRIM(type_mouvement))=%s LIMIT 1 FOR UPDATE', (aid, pid, category))
                        if cursor.fetchone():
                            existing = True
                        else:
                            repository.insert_row(GainPerteRow(id=legacy, grade=row.grade, nom=row.noms,
                                objet=category, cdsme=cdsme_from_mois_ym(month), mois_ym=month,
                                observ=reason, structure_code=row.structure))
            if existing:
                result.existing += 1
            else:
                result.added += 1
        except Exception as exc:
            result.errors.append(f'{row.noms or row.id} : {exc}')
    return result
