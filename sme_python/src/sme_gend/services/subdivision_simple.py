"""Nouvelle subdivision à partir de son seul nom.

Toutes les subdivisions des structures sont rangées comme l'import Access les a créées :
branche « _ORG — Organisationnel (hors nomenclature) », puis le nom répété aux niveaux
D et T, avec des codes dérivés du nom (``D…`` / ``T…``). L'utilisateur ne saisit que le
nom ; une subdivision du même nom déjà présente (dans une autre structure) est réutilisée
au lieu d'être recréée.
"""

from __future__ import annotations

from sme_gend.repositories.hierarchy_merge_guard import hierarchy_rows
from sme_gend.services.fonction_structure_policy import fold_label
from sme_gend.services.subdivision_creation import validate_creation_path

ORG_U_CODE = "_ORG"
ORG_U_LABEL = "Organisationnel (hors nomenclature)"


def _org_root(nodes, levels) -> int | None:
    return next((nid for nid, row in nodes.items() if levels.get(nid) == 1 and str(row[2]) == ORG_U_CODE), None)


def organisational_names(snapshot) -> list[str]:
    """Noms des subdivisions organisationnelles existantes (aide à la saisie), sans doublon."""
    nodes, levels = hierarchy_rows(snapshot)
    org = _org_root(nodes, levels)
    names: dict[str, str] = {}
    for nid, row in nodes.items():
        if levels.get(nid) == 3 and org is not None and nodes.get(row[1], (None, None))[1] == org:
            name = " ".join(str(row[3] or "").split())
            if name:
                names.setdefault(fold_label(name), name)
    return sorted(names.values(), key=str.casefold)


def find_existing_leaf(snapshot, name: str) -> int | None:
    """Feuille organisationnelle portant ce nom (casse et accents ignorés), sinon None."""
    nodes, levels = hierarchy_rows(snapshot)
    org = _org_root(nodes, levels)
    key = fold_label(" ".join((name or "").split()))
    if org is None or not key:
        return None
    for nid, row in sorted(nodes.items()):
        if levels.get(nid) == 3 and nodes.get(row[1], (None, None))[1] == org and fold_label(str(row[3] or "")) == key:
            return nid
    return None


def simple_creation_path(snapshot, name: str) -> tuple[list, str]:
    """Chemin U/D/T (format de ``validate_creation_path``) et libellé pour ``name``."""
    import hashlib

    label = " ".join((name or "").split())
    if not label:
        raise ValueError("Saisissez le nom de la subdivision.")
    if len(label) > 512:
        raise ValueError("Nom trop long (512 caractères au plus).")
    nodes, levels = hierarchy_rows(snapshot)
    leaf = find_existing_leaf(snapshot, label)
    if leaf is not None:
        parent = int(nodes[leaf][1])
        official = " ".join(str(nodes[leaf][3] or "").split()) or label  # orthographe déjà en base
        return validate_creation_path(snapshot, [int(nodes[parent][1]), parent, leaf]), official
    digest = hashlib.sha1(label.encode("utf-8")).hexdigest()[:12].upper()
    d_code, t_code = f"D{digest}", f"T{digest}"
    org = _org_root(nodes, levels)
    if org is None:
        path = [dict(code=ORG_U_CODE, libelle=ORG_U_LABEL), dict(code=d_code, libelle=label),
                dict(code=t_code, libelle=label)]
    else:
        # Niveau D déjà présent sous ce code (sans feuille) : il est réutilisé.
        d_node = next((nid for nid, row in nodes.items() if row[1] == org and str(row[2]) == d_code), None)
        path = [org, d_node if d_node is not None else dict(code=d_code, libelle=label),
                dict(code=t_code, libelle=label)]
    return validate_creation_path(snapshot, path), label
