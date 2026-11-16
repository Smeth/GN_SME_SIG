"""Calendrier des mois : quels mois montrer par défaut et comment expliquer un mois vide.

La table ``sme_periode`` contient aussi des mois créés automatiquement, sans effectifs :
mois repris de la table des mois d'Access, mois créés par une fiche datée (correction
antidatée, congé futur) ou préparés à l'avance. Ils restent en base (des fiches peuvent
y être rattachées) mais sont masqués par défaut pour ne pas faire croire à une perte
de données. Rien n'est supprimé.
"""

from __future__ import annotations

import re


def next_month(ym: str | None) -> str | None:
    match = re.fullmatch(r"(\d{4})-(\d{2})", (ym or "").strip())
    if not match:
        return None
    year, month = int(match.group(1)), int(match.group(2))
    return f"{year + month // 12:04d}-{month % 12 + 1:02d}"


def is_hidden_by_default(ym: str, *, career_count: int | None, has_archive: bool,
                         work_month: str | None, displayed_month: str | None) -> bool:
    """Vrai pour un mois sans effectifs ni archive, hors mois de travail / affiché / suivant."""
    if career_count is None or career_count > 0 or has_archive:
        return False
    return ym not in {work_month, displayed_month, next_month(work_month)}


def navigable_months(months, *, career_counts: dict | None, archives: set | frozenset = frozenset(),
                     work_month: str | None) -> list[str]:
    """Mois parcourus par les flèches ◄ ► : avec effectifs ou archive, plus le mois de travail.

    Les mois vides créés automatiquement (fiche datée, congé futur, mois préparé) sont
    sautés. Sans comptage disponible, aucun mois n'est écarté.
    """
    if career_counts is None:
        return sorted(set(months))
    keep = {m for m in months if (career_counts.get(m) or 0) > 0 or m in archives or m == work_month}
    return sorted(keep)


def neighbour_month(months: list[str], current: str | None, direction: int) -> str | None:
    """Mois précédent (direction < 0) ou suivant (> 0) dans la liste, même si ``current``
    n'en fait pas partie (consultation d'un mois vide)."""
    if not months:
        return None
    if current is None:
        return months[-1] if direction > 0 else months[0]
    if direction > 0:
        return next((m for m in months if m > current), None)
    return next((m for m in reversed(months) if m < current), None)


def empty_month_origin(statut: str | None, codsme: str | None) -> str:
    """Explication courte d'un mois sans effectifs (colonne « État »)."""
    status = (statut or "").strip().casefold()
    code = (codsme or "").strip()
    if status.startswith("ferm") and re.fullmatch(r"\d{6}", code):
        return "Repris d'Access · sans effectifs"
    if status.startswith("ferm"):
        return "Clôturé · sans effectifs"
    if status.startswith("pr"):
        return "Créé automatiquement · sans effectifs"
    return "Sans effectifs"


EMPTY_MONTHS_HELP = (
    "Mois sans effectifs : créés automatiquement, jamais importés ni ouverts.\n"
    "• « Repris d'Access » : mois connus de la table des mois d'Access, sans effectifs importés.\n"
    "• « Créé automatiquement » : mois créé pour ranger une fiche datée (correction de position "
    "antidatée, congé qui commence plus tard) ou préparé à l'avance.\n"
    "Ils restent en base car des fiches peuvent y être rattachées."
)
