"""Résumé lisible d'un document généré (Historique documents, Journal d'activité global)."""

from __future__ import annotations

from pathlib import PureWindowsPath

DOC_TYPE_LABELS: dict[str, str] = {
    "harmonisation_fonctions": "Harmonisation des fonctions",
    "attestation": "Attestation",
    "attestation_batch": "Attestations groupées",
    "soit_transmis": "Soit transmis",
    "zip": "Archive ZIP",
    "numerique": "Situation numérique",
    "period_activity": "Mouvements sur une période",
    "detaches": "Détachés",
    "liste_personnel": "Liste du personnel",
    "liste_padmin": "Liste par position administrative",
    "liste_present": "Liste des présents",
    "sme_dpf": "SME DPF",
    "dossier_pdf": "Dossier agent",
    "missions": "Missions", "desertions": "Désertions", "stages": "Stages",
    "conges": "Congés", "malades": "Malades", "punis": "Punis et détention",
    "gains_pertes": "Gains et pertes", "mise_route": "Instance de mise en route",
    "distinctions": "Attributions de distinctions",
    "distinction_template": "Modèle d’import des distinctions",
    "referentiel_structures": "Référentiel des structures",
}

FORMAT_LABELS = {"xlsx": "Excel", "xls": "Excel", "pdf": "PDF", "docx": "Word", "doc": "Word",
                 "csv": "CSV", "zip": "ZIP", "html": "HTML", "print": "Impression"}

_MOIS_FR = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
            "septembre", "octobre", "novembre", "décembre")


def doc_type_label(doc_type: str | None) -> str:
    kind = str(doc_type or "")
    return DOC_TYPE_LABELS.get(kind, kind.replace("_", " ").capitalize() or "Document")


def format_label(fmt: str | None) -> str:
    f = str(fmt or "").strip().lower()
    return FORMAT_LABELS.get(f, f.upper())


def month_label(ym: str | None) -> str:
    raw = str(ym or "").strip()
    try:
        year, month = int(raw[:4]), int(raw[5:7])
        return f"{_MOIS_FR[month - 1]} {year}"
    except (ValueError, IndexError):
        return raw


def file_name(dest: str | None) -> str:
    text = str(dest or "").strip()
    return PureWindowsPath(text).name if text else ""


def _names(persons, limit: int = 3) -> str:
    names = [str(p).strip() for p in persons or [] if str(p).strip()] if isinstance(persons, list) else []
    if not names:
        return ""
    shown = ", ".join(names[:limit])
    return shown + (f" et {len(names) - limit} autre(s)" if len(names) > limit else "")


def doc_gen_summary(entry: dict) -> str:
    """Ex. « Malades — Excel · 144 personne(s) · octobre 2026 · Malades.xlsx »."""
    kind = str(entry.get("doc_type") or "")
    parts = [f"{doc_type_label(kind)} — {format_label(entry.get('format'))}".rstrip(" —")]
    try:
        count = int(entry.get("count") or 0)
    except (TypeError, ValueError):
        count = 0
    names = _names(entry.get("persons"))
    if kind == "dossier_pdf" and names:
        parts.append(f"dossier de {names}")
    elif kind in ("attestation", "attestation_batch", "soit_transmis") and count:
        unit = "soit transmis" if kind == "soit_transmis" else "attestation(s)"
        parts.append(f"{count} {unit}" + (f" : {names}" if names else ""))
    elif count:
        parts.append(f"{count} personne(s)")
    meta = entry.get("meta") if isinstance(entry.get("meta"), dict) else {}
    sheets = meta.get("sheets")
    if isinstance(sheets, list) and sheets:
        parts.append(f"{len(sheets)} feuille(s)")
    if meta.get("revision_id"):
        parts.append(f"version SME {meta['revision_id']}")
    if entry.get("mois"):
        parts.append(month_label(entry.get("mois")))
    name = file_name(entry.get("dest"))
    if name:
        parts.append(name)
    return " · ".join(p for p in parts if p)
