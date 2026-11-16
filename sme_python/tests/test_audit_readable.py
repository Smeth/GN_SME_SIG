"""Journal sensible : chaque entrée a un libellé français et un détail lisible (pas de JSON, pas de nom de fonction)."""
from sme_gend.services.audit_readable import readable_detail
from sme_gend.services.sensitive_audit_log import format_action_label, format_entry_detail


def test_dated_correction_is_a_sentence():
    payload = {"component": "position_admin", "effective_date": "2026-01-15", "months": [
        {"month": "2026-09", "closed": True, "before": {"position_admin": "CongéAdmin"}, "after": {"position_admin": "Malade"}},
        {"month": "2026-10", "closed": False, "before": {"position_admin": "Malade"}, "after": {"position_admin": "Présent"}}]}
    entry = {"action": "dated_history_projection", "payload": payload}
    assert format_action_label("dated_history_projection") == "Correction datée de situation"
    assert format_entry_detail(entry) == ("Position : CongéAdmin → Malade, en vigueur le 15/01/2026 "
                                          "(mois touchés : 2026-09 clôturé, 2026-10)")


def test_function_name_is_replaced_by_the_values():
    payload = {"detail": "add_conge", "before": None, "after": {"kwargs": {
        "lieu": "bzv/pnr", "date_fin": None, "sme_mois": "2026-10", "type_code": "ADMIN",
        "date_debut": "2026-10-01", "observation": "RAS"}, "legacy_id": "26873"}}
    text = format_entry_detail({"action": "dossier_conge_add", "payload": payload})
    assert text == "Type ADMIN · Début 01/10/2026 · Lieu bzv/pnr · Obs. RAS"
    assert "add_conge" not in text and "2026-10" not in text


def test_update_shows_only_what_changed():
    payload = {"before": {"libelle": "CT1", "categorie": "MILITAIRE"}, "after": {"libelle": "CT2", "categorie": "MILITAIRE"}}
    assert readable_detail({"action": "dossier_diplome_update"}, payload) == "Libellé : CT1 → CT2"


def test_sensitive_changes_use_french_labels_and_dates():
    payload = {"changes": {"date_naissance": {"old": None, "new": "1998-11-14T00:00:00"}}}
    assert readable_detail({"action": "personnel_age_update"}, payload) == "Date de naissance : — → 14/11/1998"
