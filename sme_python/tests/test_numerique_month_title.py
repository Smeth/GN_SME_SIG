"""Titre du mois du NUMERIQUE : élision correcte, sans apostrophe finale."""
import pytest

from sme_gend.services.numerique_excel_export import month_title_from_mois_actif


@pytest.mark.parametrize("mois,expected", [
    ("2026-04", "Mois d'avril 2026"),
    ("2026-08", "Mois d'août 2026"),
    ("2026-10", "Mois d'octobre 2026"),
    ("2026-09", "Mois de septembre 2026"),
])
def test_month_title(mois, expected):
    assert month_title_from_mois_actif(mois) == expected
