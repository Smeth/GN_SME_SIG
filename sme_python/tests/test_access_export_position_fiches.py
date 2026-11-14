"""Export Access : TabCongeAdmin, TabPunition, TabMiseRoute, TabDetachement (une ligne par agent)."""
from dataclasses import fields
from datetime import date
from types import SimpleNamespace

from sme_gend.models.liste_generale import ListeGeneraleRow
from sme_gend.services.access_export_position_fiches import TABLES, write_position_fiches


def _item(agent_id, carriere_id, position, subdivision=None):
    values = {f.name: None for f in fields(ListeGeneraleRow)}
    values.update(id=str(carriere_id), noms="AGENT", position_admin=position, subdivision_arme=subdivision)
    return SimpleNamespace(agent_id=agent_id, row=ListeGeneraleRow(**values), access_id=f"A{agent_id}")


class _Access:
    def __init__(self):
        self.rows = {}

    def execute(self, sql, params):
        table = sql.split("INSERT INTO ")[1].split(" ")[0]
        self.rows.setdefault(table, []).append(params)


class _MySQL:
    def __init__(self, conges=(), carrieres=(), detachements=()):
        self.data = {"agent_conge": list(conges), "carriere_situation": list(carrieres),
                     "agent_position_event": list(detachements)}
        self.queries = []

    def execute(self, sql, params=()):
        self.queries.append(" ".join(sql.split()))
        self._result = next(rows for table, rows in self.data.items() if f"FROM {table}" in sql)

    def fetchall(self):
        return self._result


def test_one_access_row_per_agent_in_each_position():
    items = [_item(1, 11, "CongéAdmin"), _item(2, 12, "Punis"), _item(3, 13, "Inst Mise Route"),
             _item(4, 14, "Détaché", "EMP-PR"), _item(5, 15, "Présent"), _item(6, 16, "Prison MA")]
    mysql = _MySQL(
        conges=[(1, "Brazzaville", "Congé annuel", 9, date(2026, 10, 1), 1)],
        carrieres=[(12, "MACB", "Escroquerie", "2 ANS", None, None, None, None),
                   (13, None, None, None, "Rejoindre l'unité", "Pointe-Noire", date(2026, 10, 20), "NDS 9"),
                   (16, "Prison centrale", "Vol", "6 mois", None, None, None, None)],
        detachements=[(4, date(2023, 7, 7), "CAB-PR", "Brazzaville", "0140/MIDDL")])
    access = _Access()
    counts = write_position_fiches(access, mysql, liste_rows=items, id_map={1: "A1", 2: "A2", 3: "A3", 4: "A4", 6: "A6"},
                                   ym="2026-10", periode_id=9)
    assert counts == {"TabCongeAdmin": 1, "TabPunition": 2, "TabMiseRoute": 1, "TabDetachement": 1}
    assert access.rows["TabCongeAdmin"] == [("A1", "Brazzaville", "Congé annuel")]
    assert ("A2", "MACB", "Escroquerie", "2 ANS") in access.rows["TabPunition"]
    assert ("A6", "Prison centrale", "Vol", "6 mois") in access.rows["TabPunition"]
    assert access.rows["TabMiseRoute"] == [("A3", "Rejoindre l'unité")]          # OBS d'Access
    # DateDet au format texte d'Access ; hiérarchie (secu, secd…) laissée vide.
    assert access.rows["TabDetachement"] == [("A4", "Brazzaville", "CAB-PR", "0140/MIDDL", "07/07/2023")]


def test_missing_fiches_still_give_the_access_row_and_fallbacks():
    items = [_item(1, 11, "CongéAdmin"), _item(3, 13, "Inst Mise Route"), _item(4, 14, "Détaché", "EMP-PR")]
    mysql = _MySQL(carrieres=[(13, None, None, None, None, "Pointe-Noire", date(2026, 10, 20), "NDS 9")])
    access = _Access()
    write_position_fiches(access, mysql, liste_rows=items, id_map={1: "A1", 3: "A3", 4: "A4"},
                          ym="2026-10", periode_id=9)
    assert access.rows["TabCongeAdmin"] == [("A1", None, None)]
    # Sans observation, la fiche saisie est résumée dans OBS pour ne rien perdre.
    assert access.rows["TabMiseRoute"] == [("A3", "Destination : Pointe-Noire ; Date : 20/10/2026 ; Réf. : NDS 9")]
    # Sans fiche détachement : Autorite = sigle de la subdivision, comme SubArme dans Access.
    assert access.rows["TabDetachement"] == [("A4", None, "EMP-PR", None, None)]


def test_export_clears_the_four_tables_before_listegenerale():
    from sme_gend.services.mysql_bundle_export_to_access import _ACCESS_TABLES_CLEAR_ORDER as order
    for table in TABLES:
        assert order.index(table) < order.index("ListeGenerale")


def test_export_report_lists_the_new_tables():
    from sme_gend.services.export_report import format_export_result_html
    html_out = format_export_result_html({"sme_mois": "2026-10", "output_path": "x.mdb", "counts": {
        "TabCongeAdmin": 204, "TabPunition": 18, "TabMiseRoute": 31, "TabDetachement": 539}})
    for text in ("congés 204", "punis 18", "mises en route 31", "détachés 539"):
        assert text in html_out
