"""Résumé lisible d'une entrée du journal sensible (affichage seulement, le journal n'est pas modifié).

Les entrées gardent leur contenu technique complet (JSON) ; ce module en tire une
phrase courte en français : « Congé ADMIN · Début 01/10/2026 · Lieu bzv/pnr »,
« Position : Présent → Mission, en vigueur le 14/04/2025 (2026-09 clôturé) ».
"""

from __future__ import annotations

import re
from typing import Any

FIELD_LABELS: dict[str, str] = {
    "type_code": "Type",
    "date_debut": "Début",
    "date_fin": "Fin",
    "lieu": "Lieu",
    "observation": "Obs.",
    "obs": "Obs.",
    "quota_jours": "Jours",
    "date_desertion": "Date",
    "reference_dossier": "Réf.",
    "libelle": "Libellé",
    "categorie": "Catégorie",
    "mention": "Mention",
    "etablissement": "Établissement",
    "date_obtention": "Obtenu le",
    "structure_code": "Structure",
    "subdivision_arme": "Subdivision",
    "date_affectation": "Date",
    "fonction": "Fonction",
    "nature_libelle": "Nature",
    "nature": "Nature",
    "pathologie": "Pathologie",
    "date_constat": "Constat",
    "grade": "Grade",
    "date_grade": "Date de grade",
    "position_admin": "Position",
    "structure": "Structure",
    "subdivision_arme": "Subdivision",
    "matricule_militaire": "Matricule militaire",
    "matricule_solde": "Matricule solde",
    "noms": "Nom",
    "id": "N°",
    "date_service": "Entrée en service",
    "date_naissance": "Date de naissance",
    "diplome": "Diplôme",
    "telephone": "Téléphone",
}

# Champs techniques jamais affichés dans le résumé.
_HIDDEN = {"sme_mois", "sme_periode_mois", "legacy_id", "agent_id", "event_id", "id", "carriere_id"}

COMPONENT_LABELS = {
    "position_admin": "Position",
    "structure": "Structure",
    "fonction": "Fonction",
    "grade": "Grade",
    "subdivision": "Subdivision",
}

_ISO_DATE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})(?:[T ]00:00(?::00)?)?$")
_CODE_NAME = re.compile(r"^[a-z]+(?:_[a-z]+)+$")


def _fmt(value: Any) -> str:
    if value is None or str(value).strip() == "":
        return "—"
    text = " ".join(str(value).split())
    match = _ISO_DATE.match(text)
    if match:
        return f"{match.group(3)}/{match.group(2)}/{match.group(1)}"
    return text if len(text) <= 60 else text[:57] + "…"


def _fields(data: Any) -> dict[str, Any]:
    if not isinstance(data, dict):
        return {}
    if isinstance(data.get("kwargs"), dict):
        data = data["kwargs"]
    return {k: v for k, v in data.items() if k not in _HIDDEN and not isinstance(v, (dict, list))}


def _label(field: str) -> str:
    from sme_gend.services.sensitive_data_policy import SENSITIVE_FIELD_LABELS_FR

    return FIELD_LABELS.get(field) or SENSITIVE_FIELD_LABELS_FR.get(field) or field.replace("_", " ").capitalize()


def _describe(values: dict[str, Any]) -> str:
    """Valeurs renseignées, dans l'ordre du dictionnaire de libellés puis le reste."""
    order = [k for k in FIELD_LABELS if k not in ("observation", "obs")] + ["observation", "obs"]
    keys = sorted((k for k, v in values.items() if v not in (None, "")),
                  key=lambda k: order.index(k) if k in order else len(order) - 2)
    return " · ".join(f"{_label(k)} {_fmt(values[k])}" for k in keys)


def _changes(before: dict[str, Any], after: dict[str, Any]) -> str:
    keys = [k for k in dict.fromkeys([*before, *after]) if before.get(k) != after.get(k)]
    return " ; ".join(f"{_label(k)} : {_fmt(before.get(k))} → {_fmt(after.get(k))}" for k in keys)


def _dated_projection(payload: dict[str, Any]) -> str:
    component = str(payload.get("component") or "")
    label = COMPONENT_LABELS.get(component, _label(component) if component else "Situation")
    months = [m for m in payload.get("months") or [] if isinstance(m, dict)]
    head = ""
    if months:
        first = months[0]
        head = f"{label} : {_fmt((first.get('before') or {}).get(component))} → {_fmt((first.get('after') or {}).get(component))}"
    else:
        head = f"{label} corrigé(e)"
    if payload.get("effective_date"):
        head += f", en vigueur le {_fmt(payload['effective_date'])}"
    if months:
        parts = [str(m.get("month") or "?") + (" clôturé" if m.get("closed") else "") for m in months]
        head += f" (mois touchés : {', '.join(parts)})"
    return head


def readable_detail(entry: dict[str, Any], payload: dict[str, Any] | None = None) -> str:
    """Phrase lisible pour la colonne Détail ; « — » si rien d'exploitable."""
    action = str(entry.get("action") or "")
    if payload is None:
        from sme_gend.services.sensitive_audit_log import entry_payload

        payload = entry_payload(entry)
    payload = payload or {}

    if action == "dated_history_projection":
        return _dated_projection(payload)

    changes = payload.get("changes") or entry.get("changes")
    if isinstance(changes, dict) and changes:
        parts = [f"{_label(field)} : {_fmt(d.get('old'))} → {_fmt(d.get('new'))}"
                 for field, d in changes.items() if isinstance(d, dict)]
        if parts:
            return " ; ".join(parts[:8])

    before, after = _fields(payload.get("before")), _fields(payload.get("after"))
    if before and after:
        text = _changes(before, after)
        if text:
            return text
    if after or before:
        text = _describe(after or before)
        if text:
            return text

    detail = str(payload.get("detail") or entry.get("detail") or "").strip()
    if detail and not _CODE_NAME.match(detail):
        return detail
    return "—"


# --------------------------------------------------------------------------------------
# Journal d'activité global (toutes les actions, pas seulement les données sensibles).

def _short_join(items, limit=6) -> str:
    items = [i for i in items if i]
    return "; ".join(items[:limit]) + (f" (+{len(items) - limit})" if len(items) > limit else "")


def _plain(payload: dict, *, skip=()) -> str:
    """Valeurs simples en « Libellé : valeur », jamais de JSON brut."""
    parts = []
    for key, value in payload.items():
        if key in skip or key in _HIDDEN or value in (None, "", [], {}):
            continue
        if isinstance(value, dict):
            value = ", ".join(f"{_label(k)} {_fmt(v)}" for k, v in value.items()
                              if not isinstance(v, (dict, list)) and v not in (None, ""))
        elif isinstance(value, list):
            value = ", ".join(_fmt(v) for v in value[:5] if not isinstance(v, (dict, list)))
        if value:
            parts.append(f"{_label(key)} : {_fmt(value)}")
    return _short_join(parts)


_TABLE_LABELS = {
    "agent_mission": "missions", "agent_malade": "malades", "agent_desertion": "désertions",
    "parcours_stage": "stages", "agent_conge_access": "congés", "mouvement_effectif": "mouvements",
    "carriere_situation": "situations", "ref_ref_grade": "grades", "ref_ref_structure": "structures",
}

_ENTITY_ACTIONS = {
    "grade_insignia_change": "Insigne du grade {}",
    "fonction_create": "Fonction n° {}",
    "workflow_task_create": "Tâche n° {}",
    "punition_update": "Fiche punition de la ligne {}",
    "sme_month_fill": "Mois {}",
}


def activity_readable_detail(entry: dict) -> str:
    """Phrase lisible pour la colonne Détail du journal d'activité global."""
    module = str(entry.get("module") or "")
    action = str(entry.get("action") or "")
    payload = entry.get("payload") if isinstance(entry.get("payload"), dict) else {}
    motif = payload.get("edit_motif") or payload.get("motif")
    suffix = f" — motif : {motif}" if motif else ""

    if module == "auth":
        text = _auth_detail(action, str(payload.get("detail") or "").strip())
        if text:
            return text
    if module == "doc_gen":
        from sme_gend.services.doc_gen_readable import doc_gen_summary

        return doc_gen_summary(payload)
    if module == "sensitive_data" or action in ("dated_history_projection",):
        return readable_detail(entry, payload) + suffix
    if action in ("update", "create", "delete", "restore") and isinstance(payload.get("changes"), dict):
        changes = payload["changes"]
        parts = [f"{_label(f)} : {_fmt(d.get('old'))} → {_fmt(d.get('new'))}"
                 for f, d in changes.items() if isinstance(d, dict) and f not in ("id",)]
        if action == "create":
            name = (changes.get("noms") or {}).get("new") if isinstance(changes.get("noms"), dict) else None
            head = f"Nouvelle fiche{' : ' + name if name else ''}"
            return head + suffix
        return (_short_join(parts) or "Fiche enregistrée sans changement visible") + suffix
    if action == "personnel_dossier_opened":
        return f"Dossier de {payload.get('personnel_nom') or '?'} (N° {payload.get('legacy_agent_id') or '?'})"
    if action in _ENTITY_ACTIONS and payload.get("entity_id") is not None:
        return _ENTITY_ACTIONS[action].format(payload["entity_id"])
    if action == "user_paths_mysql_settings_saved":
        return (f"Serveur {payload.get('mysql_host', '?')}:{payload.get('mysql_port', '?')}, "
                f"base {payload.get('mysql_database', '?')}")
    if action == "sme_active_month":
        return f"Mois de travail : {payload.get('mois', '?')}"
    if action == "mysql_bundle_import_access":
        counts = payload.get("ref_counts") if isinstance(payload.get("ref_counts"), dict) else {}
        shown = [f"{n} {_TABLE_LABELS[k]}" for k, n in counts.items() if k in _TABLE_LABELS and n]
        return f"Mois {payload.get('sme_mois', '?')}" + (" — " + ", ".join(shown) if shown else "")
    if action in ("sme_month_import_existing_db", "sme_month_closure_piste_a"):
        warnings = payload.get("warnings") if isinstance(payload.get("warnings"), list) else []
        parts = []
        if payload.get("mois_cloture"):
            parts.append(f"mois {payload['mois_cloture']} clôturé")
        if payload.get("mois_suivant"):
            parts.append(f"mois suivant {payload['mois_suivant']}")
        source = payload.get("source_file") or payload.get("data_archive")
        if source:
            from sme_gend.services.doc_gen_readable import file_name

            parts.append(f"fichier {file_name(source)}")
        parts.append(f"{len(warnings)} avertissement(s)" if warnings else "aucun avertissement")
        text = ", ".join(parts)
        return text[:1].upper() + text[1:] + (f" : {warnings[0]}" if warnings else "")
    if action == "sme_preclosure_report":
        report = payload.get("report") if isinstance(payload.get("report"), dict) else {}
        checks = report.get("checks") if isinstance(report.get("checks"), list) else []
        titles = [str(c.get("title")) for c in checks if isinstance(c, dict) and c.get("title")]
        head = f"Avant clôture de {report.get('mois_cloture', '?')}"
        return head + (f" : {len(titles)} point(s) — " + ", ".join(titles[:4]) if titles else " : aucun point bloquant")

    detail = str(payload.get("detail") or "").strip()
    if detail and not _CODE_NAME.match(detail):
        return detail + suffix
    return (_plain(payload, skip=("detail", "edit_motif", "motif", "before", "after")) or "—") + suffix


_ROLE_NAMES = {"super_admin": "Super administrateur", "admin": "Administrateur",
               "operateur": "Opérateur", "lecteur": "Lecteur"}
_SESSION_MODES = {"off": "illimitées", "single": "un seul poste par compte", "limited": "limitées"}


def _auth_detail(action: str, detail: str) -> str:
    if action in ("login", "logout", "password_changed", "password_changed_self", "user_locked",
                  "user_unlocked", "user_deleted", "session_revoked") and detail:
        return f"Compte {detail}"
    if action == "login_failed" and detail:
        return f"Compte {detail}"
    if action == "role_updated" and detail:
        return f"Rôle {_ROLE_NAMES.get(detail, detail)}"
    if action == "user_created" and detail:
        import re

        match = re.fullmatch(r"(.+) \((\w+)\)", detail)
        if match:
            return f"Compte {match.group(1)} — rôle {_ROLE_NAMES.get(match.group(2), match.group(2))}"
        return f"Compte {detail}"
    if action == "auth_settings" and "=" in detail:
        values = dict(token.split("=", 1) for token in detail.split() if "=" in token)
        parts = []
        if "enabled" in values:
            parts.append("connexion obligatoire" if values["enabled"] == "True" else "connexion désactivée")
        if "timeout" in values:
            parts.append(f"session {values['timeout']} min")
        if "attempts" in values:
            parts.append(f"{values['attempts']} essais")
        if "lockout" in values:
            parts.append(f"blocage {values['lockout'].replace('min', ' min')}")
        if "sessions" in values:
            parts.append(f"sessions simultanées {_SESSION_MODES.get(values['sessions'], values['sessions'])}")
        if "max_postes" in values and values.get("sessions") != "off":
            parts.append(f"{values['max_postes']} poste(s) max")
        if "remember" in values:
            parts.append("identifiant mémorisé" if values["remember"] == "True" else "identifiant non mémorisé")
        return " · ".join(parts)
    return ""
