"""Nomenclature des ordres, décorations et médailles de la République du Congo.

Sources consultées (novembre 2026) : Wikipédia « Liste des ordres, décorations et
médailles de la république du Congo », semon.fr (décorations du Congo), Journal
officiel (sgg.cg) : décret de 2011 créant la médaille du 50e anniversaire des Forces
armées congolaises et de la Gendarmerie nationale, décret de 2023 conférant la
Médaille d'honneur (grade de médaille d'or).

Préséance : seul le rang de l'Ordre du Dévouement congolais, « immédiatement après
l'Ordre du Mérite congolais », est établi par les sources ; les autres rangs sont un
ordre de travail à faire confirmer par la Grande chancellerie des ordres nationaux.
Non reprise faute de source sûre : « Croix de la Bravoure militaire » (rattachement au
Congo-Brazzaville incertain). L'utilisateur peut l'ajouter dans la Nomenclature.
"""

from __future__ import annotations

from sme_gend.models.distinction_ref import DISTINCTION_KIND_MEDAILLE

# (code, libellé court, libellé long, catégorie, préséance) — table ref_decoration.
CONGO_DECORATIONS = (
    ("OMC", "Ordre du Mérite congolais", "Ordre du Mérite congolais", "Ordre national", 10),
    ("ODC", "Ordre du Dévouement congolais", "Ordre du Dévouement congolais", "Ordre national", 20),
    ("ONP", "Ordre national de la Paix", "Ordre national de la Paix", "Ordre national", 30),
    ("OMA", "Ordre du Mérite agricole", "Ordre du Mérite agricole", "Ordre de mérite", 40),
    ("OMS", "Ordre du Mérite sportif", "Ordre du Mérite sportif", "Ordre de mérite", 50),
    ("CVM", "Croix de la Valeur militaire", "Croix de la Valeur militaire", "Décoration militaire", 60),
    ("OCR", "Ordre de Compagnon de la Révolution", "Ordre de Compagnon de la Révolution",
     "Ordre — n'est plus décerné (depuis 1991)", 90),
    ("OVA", "Ordre de la Vaillance", "Ordre de la Vaillance",
     "Ordre — n'est plus décerné (supprimé en 1990)", 91),
)

# Table ref_medaille.
CONGO_MEDAILLES = (
    ("MH", "Médaille d'honneur", "Médaille d'honneur", "Médaille d'honneur", 100),
    ("MHBG", "Médaille d'honneur des blessés et victimes de guerre",
     "Médaille d'honneur pour blessés, mutilés et victimes de guerre", "Médaille d'honneur", 110),
    ("MHPOL", "Médaille d'honneur de la Police", "Médaille d'honneur de la Police", "Médaille d'honneur", 120),
    ("MHJUS", "Médaille d'honneur des Professions de justice",
     "Médaille d'honneur des Professions de justice", "Médaille d'honneur", 130),
    ("MHSP", "Médaille d'honneur de la Santé publique", "Médaille d'honneur de la Santé publique",
     "Médaille d'honneur", 140),
    ("MHRST", "Médaille d'honneur de la Recherche scientifique",
     "Médaille d'honneur de la Recherche scientifique et technologique", "Médaille d'honneur", 150),
    ("M50FAC", "Médaille du 50e anniversaire des FAC et de la GN",
     "Médaille du 50e anniversaire des Forces armées congolaises et de la Gendarmerie nationale",
     "Médaille commémorative", 200),
)

# Liste française créée par les anciennes versions : retirée si personne ne la porte.
LEGACY_FRENCH_SEED = {
    "ref_medaille": (("MM", "Médaille militaire"), ("CSM", "Croix du combattant"),
                     ("ONM", "Médaille de la Gendarmerie")),
    "ref_decoration": (("LH", "Légion d'honneur"), ("ONM_ORD", "Ordre national du Mérite"),
                       ("MDN", "Médaille de la Défense")),
}

CATEGORIES = (
    "Ordre national",
    "Ordre de mérite",
    "Décoration militaire",
    "Médaille d'honneur",
    "Médaille commémorative",
    "Distinction étrangère",
)

ORDER_GRADES = ("Chevalier", "Officier", "Commandeur", "Grand officier", "Grand-croix")
MEDAL_CLASSES = ("Bronze", "Argent", "Or")

PRESEANCE_HELP = ("Rang protocolaire : plus le nombre est petit, plus la distinction est élevée "
                  "(ordre d'affichage dans les listes et les dossiers).")


def distinction_type_label(kind: str, categorie: str | None) -> str:
    """« Médaille », « Ordre » ou « Décoration » pour l'affichage."""
    if kind == DISTINCTION_KIND_MEDAILLE:
        return "Médaille"
    return "Ordre" if (categorie or "").strip().casefold().startswith("ordre") else "Décoration"


def grade_suggestions(kind: str, categorie: str | None) -> tuple[str, ...]:
    """Grades ou classes proposés (saisie libre : la liste n'est qu'une aide)."""
    cat = (categorie or "").strip().casefold()
    if cat.startswith("ordre"):
        return ORDER_GRADES
    if kind == DISTINCTION_KIND_MEDAILLE and "honneur" in cat:
        return MEDAL_CLASSES
    return ()


def label_with_grade(libelle: str | None, grade: str | None) -> str:
    text = (libelle or "").strip() or "—"
    grade = (grade or "").strip()
    return f"{text} — {grade}" if grade else text
