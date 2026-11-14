"""Règle métier : une mutation n'emporte jamais la fonction.

Quand un agent change de structure ou de subdivision, il quitte son poste :
la fonction reste sans titulaire dans l'ancienne affectation et l'agent
arrive sans fonction dans la nouvelle. Sa nouvelle fonction lui est
attribuée ensuite, explicitement.

Compléter une affectation vide (structure ou subdivision jusque-là non
renseignée) n'est pas une mutation : la fonction est conservée.
"""

from __future__ import annotations

from typing import Protocol

from sme_gend.services.fonction_structure_policy import fold_label


class _AffectationRow(Protocol):
    structure: str | None
    subdivision_arme: str | None
    fonction: str | None


def _changed(old: str | None, new: str | None) -> bool:
    a, b = fold_label(old), fold_label(new)
    return bool(a) and bool(b) and a != b


def is_mutation(
    old_structure: str | None,
    old_subdivision: str | None,
    new_structure: str | None,
    new_subdivision: str | None,
) -> bool:
    """True si l'agent quitte son affectation (structure ou subdivision remplacée)."""
    return _changed(old_structure, new_structure) or _changed(old_subdivision, new_subdivision)


def fonction_after_mutation(before: _AffectationRow, after: _AffectationRow) -> str | None:
    """Fonction à enregistrer pour ``after``.

    En cas de mutation, l'ancienne fonction n'est pas emportée (None). Une
    fonction différente, choisie explicitement en même temps, est conservée.
    """
    fonction = (after.fonction or "").strip() or None
    if not fonction:
        return None
    if not is_mutation(
        before.structure, before.subdivision_arme, after.structure, after.subdivision_arme
    ):
        return fonction
    if fold_label(fonction) == fold_label(before.fonction):
        return None
    return fonction


def loses_fonction(before: _AffectationRow, after: _AffectationRow) -> bool:
    """True si la mutation retire sa fonction à l'agent."""
    return bool((before.fonction or "").strip()) and fonction_after_mutation(before, after) is None
