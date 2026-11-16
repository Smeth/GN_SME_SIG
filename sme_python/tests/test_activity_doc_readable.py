"""Journal d'activité global et Historique documents : détails lisibles (jamais de JSON brut)."""
from sme_gend.services.activity_audit_log import activity_action_label, activity_detail
from sme_gend.services.doc_gen_readable import doc_gen_summary


def _entry(module, action, payload):
    return {"module": module, "action": action, "payload": payload}


def test_personnel_update_lists_changes_with_motif():
    e = _entry("personnel", "update", {"edit_motif": "Erreur de saisie",
                                         "changes": {"sexe": {"old": None, "new": "M"},
                                                     "grade": {"old": "LTN", "new": "CNE"}}})
    assert activity_detail(e) == "Sexe : — → M; Grade : LTN → CNE — motif : Erreur de saisie"


def test_creation_and_dossier_opening():
    created = _entry("personnel", "create", {"changes": {"id": {"old": "0", "new": "11407"},
                                                         "noms": {"old": None, "new": "OYERI YOKA"}}})
    assert activity_detail(created) == "Nouvelle fiche : OYERI YOKA"
    opened = _entry("consultation", "personnel_dossier_opened",
                    {"personnel_nom": "KANGA ITOUA", "legacy_agent_id": "23038"})
    assert activity_detail(opened) == "Dossier de KANGA ITOUA (N° 23038)"


def test_technical_actions_get_french_labels_and_details():
    e = _entry("reference", "grade_insignia_change", {"entity_id": "SDT"})
    assert activity_action_label(e) == "Référentiels — Insigne de grade modifié"
    assert activity_detail(e) == "Insigne du grade SDT"
    mysql = _entry("system", "user_paths_mysql_settings_saved",
                   {"mysql_host": "192.168.0.8", "mysql_port": 3306, "mysql_database": "smegend"})
    assert activity_detail(mysql) == "Serveur 192.168.0.8:3306, base smegend"
    settings = _entry("auth", "auth_settings", {"detail": "enabled=True timeout=480 remember=False attempts=5 "
                                                         "lockout=15min sessions=off max_postes=2"})
    assert "{" not in activity_detail(settings) and "session 480 min" in activity_detail(settings)
    created = _entry("auth", "user_created", {"detail": "SAMBA (operateur)"})
    assert activity_detail(created) == "Compte SAMBA — rôle Opérateur"


def test_unknown_payload_is_never_raw_json():
    e = _entry("workflow", "unknown_action", {"mois": "2026-10", "options": {"force": True}})
    text = activity_detail(e)
    assert "{" not in text and "Mois : 2026-10" in text


def test_document_summary_and_label():
    payload = {"doc_type": "malades", "format": "xlsx", "count": 144, "mois": "2026-10",
               "dest": r"C:\Users\X\Desktop\Malades.xlsx"}
    assert doc_gen_summary(payload) == "Malades — Excel · 144 personne(s) · octobre 2026 · Malades.xlsx"
    assert activity_action_label(_entry("doc_gen", "doc_gen", payload)) == "Documents générés — Malades"
    dossier = {"doc_type": "dossier_pdf", "format": "pdf", "count": 1, "persons": ["AKOUANGUE Gervais"]}
    assert doc_gen_summary(dossier) == "Dossier agent — PDF · dossier de AKOUANGUE Gervais"


def test_document_history_detail_window_is_complete():
    from sme_gend.ui.views.doc_gen_log_view import _entry_details, _entry_summary
    entry = {"doc_type": "numerique", "format": "xlsx", "count": 5705, "mois": "2026-10", "actor": "admin",
             "ts_utc": "2026-11-16T02:29:04+00:00", "dest": r"C:\Docs\Situation.xlsx",
             "meta": {"sheets": ["LISTE GENERALE", "NUMERIQUE"], "export_mode": "direct"}, "persons": []}
    assert _entry_summary(entry) == ("Situation numérique — Excel · 5705 personne(s) · 2 feuille(s) · "
                                     "octobre 2026 · Situation.xlsx")
    details = _entry_details(entry)
    assert "Feuilles (2) : LISTE GENERALE, NUMERIQUE" in details and "Mois SME : octobre 2026" in details
    assert "par admin" in details and "Mode d'export : direct" in details
