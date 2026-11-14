"""Utilitaires partagés par les exports SME (classeur officiel NUMERIQUE et SME DPF).

Les anciens constructeurs de classeurs « nettoyés » (``build_numerique`` et
``build_dpf``) ont été supprimés : aucun écran ne les appelait, et leurs règles
(stagiaires internes comptés indisponibles) contredisaient celles du modèle officiel.
Les exports réels sont :
  * SME / NUMERIQUE : ``numerique_model_export.build_from_model`` (modèle officiel) ;
  * SME DPF : ``sme_dpf_template`` (son propre modèle et ses propres règles).
"""
from sme_gend.services.excel_style_helpers import grade_to_abbrev


def list_cells(row, number, gmap):
    """Cellules d'une ligne de la LISTE GENERALE (17 colonnes du modèle officiel)."""
    return [number, row.noms, row.date_naissance, row.lieu_naissance, grade_to_abbrev(row.grade, gmap),
            row.date_grade, row.date_service, row.ndecision, row.matricule_militaire, row.matricule_solde,
            row.position_admin, row.fonction, row.subdivision_arme, row.diplome, row.date_obtention,
            row.structure, row.obs]


def _movements(settings, mois, rows, *, dpf=False):
    """Gains et pertes du mois ; pour le DPF, limités à son périmètre."""
    from sme_gend.services.monthly_movements import export_month_movements
    movements = export_month_movements(settings, mois)
    if dpf:
        keys = {r.satellite_join_key() for r in rows}
        names = {(r.noms or "").casefold() for r in rows}
        from sme_gend.services.sme_dpf_scope import DPF_STRUCTURE_CODES
        movements = [m for m in movements if str(m.id) in keys
                     or (getattr(m, "structure_code", "") or "").upper() in DPF_STRUCTURE_CODES
                     or (m.nom or "").casefold() in names]
    return movements
