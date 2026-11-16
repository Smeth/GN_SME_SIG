"""Ajout d'une même période de congé aux dossiers de plusieurs agents."""

from dataclasses import dataclass, field
from datetime import date
from typing import Callable

from sme_gend.config.settings import Settings
from sme_gend.models.liste_generale import ListeGeneraleRow


@dataclass
class BulkCongeResult:
    added: int = 0
    duplicate_agents: int = 0
    errors: list[str] = field(default_factory=list)
    details: list[str] = field(default_factory=list)
    successful_row_ids: set[str] = field(default_factory=set)


def add_bulk_conge(
    settings: Settings,
    rows: list[ListeGeneraleRow],
    values: dict,
    report: Callable[[str], None] = lambda _message: None,
    *,
    undo_sink: dict | None = None,
) -> BulkCongeResult:
    from sme_gend.repositories.mysql_connection import CommittedMirrorError
    from sme_gend.services.agent_conge_service import CONGE_TYPE_LABELS, quota_days_between
    from sme_gend.services.agent_dossier_events_service import AgentDossierEventsService
    from sme_gend.services.sme_editing_policy import evaluate_editing_state_for_settings
    from sme_gend.services.temporal_events import position_edit

    values = dict(values)
    debut = values.get("date_debut")
    fin = values.get("date_fin")
    # Dates facultatives : seules des dates présentes et incohérentes sont refusées.
    if (
        values.get("type_code") not in CONGE_TYPE_LABELS
        or (debut is not None and not isinstance(debut, date))
        or (fin is not None and not isinstance(fin, date))
        or (debut is not None and fin is not None and fin < debut)
    ):
        raise ValueError("Type et dates de congé invalides.")
    values["quota_jours"] = quota_days_between(debut, fin)

    service = AgentDossierEventsService(settings)
    result = BulkCongeResult()
    seen: set[str] = set()
    for row in rows:
        label = row.noms or row.id
        key = row.satellite_join_key()
        try:
            if not key:
                raise ValueError("Identifiant de liaison du dossier manquant.")
            normalized_key = key.casefold()
            if normalized_key in seen:
                result.duplicate_agents += 1
                result.successful_row_ids.add(row.id)
                result.details.append(f"{label} : ligne en double ignorée.")
                continue
            state = evaluate_editing_state_for_settings(settings)
            if state.locked:
                raise PermissionError(state.detail)
            from contextlib import nullcontext
            from sme_gend.services.personnel_service import _personnel_write
            from sme_gend.services.position_change_undo import tracked_change
            # Avec Ctrl+Z demandé, la copie de l'historique et le congé partagent une
            # transaction (la copie doit voir exactement ce que le congé a écrit).
            transaction = (_personnel_write(settings, reason='bulk_conge')
                           if undo_sink is not None else nullcontext())
            with transaction, tracked_change(settings, row.id, undo_sink), position_edit(settings, row):
                service.add_conge(key, **values)
            seen.add(normalized_key)
            result.added += 1
            result.successful_row_ids.add(row.id)
        except CommittedMirrorError:
            seen.add(key.casefold())
            result.added += 1
            result.successful_row_ids.add(row.id)
            result.details.append(
                f"{label} : congé confirmé dans MySQL ; copie locale du journal à vérifier. "
                "Ne recommencez pas l’ajout."
            )
        except Exception as exc:
            result.errors.append(f"{label} : {exc}")
        finally:
            report(f"{label} — traité")
    return result
