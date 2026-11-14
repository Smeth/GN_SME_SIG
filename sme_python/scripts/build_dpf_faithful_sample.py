"""Read the selected SME month and verify the template-preserving export."""
from collections import Counter
from pathlib import Path
import json

from sme_gend.config.settings import get_settings
from sme_gend.repositories.grade_repository import GradeRepository
from sme_gend.repositories.numerique_satellite_repository import NumeriqueSatelliteRepository
from sme_gend.services.sme_dpf_service import SmeDpfService
from sme_gend.services.sme_dpf_excel_export import resolve_sme_dpf_template
from sme_gend.services.sme_dpf_template import build_template_dpf
from sme_gend.services.export_workbook_tables import export_details
from sme_gend.services.clean_sme_exports import _movements

settings = get_settings()
bundle = SmeDpfService(settings).load_bundle()
destination = Path('outputs/dpf-modele-20261108') / f'SME_DPF_{bundle.mois}_modele.xlsx'
grades = GradeRepository(settings).fetch_all()
details = export_details(NumeriqueSatelliteRepository(settings))
build_template_dpf(resolve_sme_dpf_template(settings), destination, bundle, grades, details,
                   movements=_movements(settings,bundle.mois,bundle.liste_gnle,dpf=True))
print(json.dumps({'file':str(destination.resolve()),'month':bundle.mois,'agents':bundle.total,
                  'grades':dict(Counter(row.grade for row in bundle.liste_gnle))},ensure_ascii=True))
