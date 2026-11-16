"""Exports Excel : le grade est écrit en abréviation même si l'écran ne fournit pas le référentiel."""
from openpyxl import load_workbook

from sme_gend.models.grade_ref import GradeRefRow
from sme_gend.models.liste_generale import ListeGeneraleRow
from sme_gend.models.numerique_satellite import MaladeDetail
from sme_gend.services import grade_label_format


def _row():
    values = {f: None for f in ListeGeneraleRow.__dataclass_fields__}
    values.update(id="23004", noms="ATIPO Jean", grade="COLONEL-MAJOR", structure="CS-DPF", position_admin="Malade")
    return ListeGeneraleRow(**values)


def test_malades_export_loads_grades_when_screen_gives_none(tmp_path, monkeypatch):
    from sme_gend.services import malade_punis_export

    loaded = []
    monkeypatch.setattr(grade_label_format, "export_grade_rows",
                        lambda grades, settings=None: loaded.append(settings) or [GradeRefRow("CLM", "COLONEL-MAJOR", 2, None)])
    monkeypatch.setattr(malade_punis_export, "export_grade_rows", grade_label_format.export_grade_rows)
    monkeypatch.setattr("sme_gend.services.doc_gen_log.log_saved_list", lambda *a, **k: None)
    dest = tmp_path / "Malades.xlsx"
    malade_punis_export.export_malades_workbook(dest, rows=[_row()], details={"23004": MaladeDetail(None, None, None)},
                                                settings="SETTINGS")
    assert loaded == ["SETTINGS"]
    ws = load_workbook(dest).active
    assert ws.cell(3, 3).value == "CLM"


def test_export_grade_rows_prefers_given_list_and_tolerates_missing_settings():
    given = [GradeRefRow("CNE", "CAPITAINE", 5, None)]
    assert grade_label_format.export_grade_rows(given, settings=object()) == given
    assert grade_label_format.export_grade_rows(None, None) == []
    assert grade_label_format.format_grade_display("CAPITAINE", given) == "CNE"
