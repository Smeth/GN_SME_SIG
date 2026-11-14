"""Export Excel de la liste « Instance de mise en route » affichée."""

from __future__ import annotations

from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Font

from sme_gend.models.liste_generale import ListeGeneraleRow
from sme_gend.services.excel_style_helpers import writable_cell, write_literal_cell_value
from sme_gend.services.export_progress import export_phase, export_rows, tracked_export
from sme_gend.services.grade_label_format import format_grade_display
from sme_gend.services.malade_punis_export import _autosize

MISE_ROUTE_HEADERS = ("Id liste", "Nom", "Grade", "Structure", "Padmin actuel",
                      "Destination", "Date de mise en route", "Référence", "Observation")


@tracked_export
def export_mise_route_workbook(dest: Path, *, rows: list[ListeGeneraleRow], details=None,
                               grades=None, settings=None) -> None:
    """``details`` : {id ligne carrière: MiseRouteDetail}."""
    details = details or {}
    wb = Workbook()
    ws = wb.active
    ws.title = "Mise en route"
    write_literal_cell_value(ws, 1, 1, "Instances de mise en route")
    writable_cell(ws, 1, 1).font = Font(bold=True)
    for col, header in enumerate(MISE_ROUTE_HEADERS, start=1):
        write_literal_cell_value(ws, 2, col, header)
        writable_cell(ws, 2, col).font = Font(bold=True)
    for i, r in enumerate(export_rows(rows), start=3):
        d = details.get(str(r.id or ""))
        day = d.date_mise_route.strftime("%d/%m/%Y") if d and d.date_mise_route else ""
        values = (r.id or "", r.noms or "", format_grade_display(r.grade, grades), r.structure or "",
                  r.position_admin or "", (d.destination if d else "") or "", day,
                  (d.reference if d else "") or "", (d.observation if d else "") or "")
        for col, value in enumerate(values, start=1):
            write_literal_cell_value(ws, i, col, value)
    _autosize(ws, MISE_ROUTE_HEADERS, 3, max(3, len(rows) + 2))
    export_phase("write", total=1, detail="Écriture du document final")
    wb.save(dest)
    export_phase("finalize", detail="Confirmation du fichier et historique")
    from sme_gend.services.doc_gen_log import log_saved_list
    log_saved_list(dest, rows, doc_type="mise_route", settings=settings)
