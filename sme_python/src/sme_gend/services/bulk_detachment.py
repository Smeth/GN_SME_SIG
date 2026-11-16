"""Dated detachment: assignment and administrative position commit together."""
from dataclasses import dataclass, field



@dataclass
class BulkDetachmentResult:
    successful_row_ids: set[str] = field(default_factory=set)
    errors: list[str] = field(default_factory=list)


def detach_agents(settings, rows, fiche, report=lambda message: None, *, permission='effectifs.edition',
                  undo_sink=None):
    """Détache les agents : même fiche que Access TabDetachement (DateDet, Autorite, Lieu, RefNds)."""
    from sme_gend.services.action_permissions import assert_any_permission
    from sme_gend.services.sensitive_data_policy import assert_may_edit_personnel
    from sme_gend.services.sme_editing_policy import evaluate_editing_state_for_settings
    from sme_gend.services.personnel_service import _personnel_write, PersonnelService
    from sme_gend.services.agent_dossier_service import AgentDossierService
    from sme_gend.services.detachement import write_detachment
    from sme_gend.repositories.write_guard import lock_agent
    from sme_gend.repositories.mysql_connection import CommittedMirrorError
    from sme_gend.services.liste_generale_cache import invalidate_liste_cache

    if permission not in ('effectifs.edition', 'effectifs.sme_dpf'):
        raise ValueError('Permission de saisie inconnue.')
    assert_any_permission(permission)
    assert_may_edit_personnel()
    fiche = fiche.validated()
    dossier = AgentDossierService(settings)
    personnel = PersonnelService(settings)
    result = BulkDetachmentResult()
    seen = set()
    for number, row in enumerate(rows, 1):
        report(f'Détachement de l’agent {number} / {len(rows)}')
        try:
            assert_any_permission(permission)
            assert_may_edit_personnel()
            state = evaluate_editing_state_for_settings(settings)
            if state.locked:
                raise PermissionError(state.detail)
            with _personnel_write(settings, reason='bulk_detachment'):
                aid = dossier.agent_id_for_row(row)
                if aid in seen:
                    result.successful_row_ids.add(row.id)
                    continue
                if lock_agent(settings, agent_id=aid) is None:
                    raise ValueError('Agent introuvable. Actualisez la liste.')
                current = personnel.get_by_id(row.id)
                fields = ('structure', 'position_admin', 'subdivision_arme', 'fonction')
                if current is None or any(getattr(current, f) != getattr(row, f) for f in fields):
                    raise ValueError('La situation a changé. Actualisez avant de recommencer.')
                from sme_gend.services.position_change_undo import tracked_change
                with tracked_change(settings, row.id, undo_sink):
                    write_detachment(settings, row, fiche, baseline=row.position_admin)
            seen.add(aid)
            result.successful_row_ids.add(row.id)
        except CommittedMirrorError:
            seen.add(aid)
            result.successful_row_ids.add(row.id)
            result.errors.append(f'{row.noms or row.id} : enregistré dans MySQL ; copie locale du journal à vérifier.')
        except Exception as exc:
            result.errors.append(f'{row.noms or row.id} : {exc}')
    if result.successful_row_ids:
        invalidate_liste_cache(settings)
    return result
