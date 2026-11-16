"""Calendrier des mois : les mois sans effectifs sont masqués par défaut et expliqués."""
import pytest

from sme_gend.services.sme_month_listing import empty_month_origin, is_hidden_by_default, next_month


def test_next_month_wraps_the_year():
    assert next_month("2026-10") == "2026-11" and next_month("2026-12") == "2027-01"
    assert next_month("") is None


@pytest.mark.parametrize("ym, count, archive, hidden", [
    ("2026-09", 5702, False, False),   # effectifs : toujours visible
    ("2026-10", 0, False, False),      # mois de travail
    ("2026-11", 0, False, False),      # mois suivant
    ("2026-06", 0, False, True),       # créé par une fiche datée
    ("2025-03", 0, True, False),       # archive disque : visible
    ("2025-04", None, False, False),   # comptage indisponible : on ne masque rien
])
def test_default_visibility(ym, count, archive, hidden):
    assert is_hidden_by_default(ym, career_count=count, has_archive=archive,
                                work_month="2026-10", displayed_month="2026-10") is hidden


def test_empty_month_origin():
    assert empty_month_origin("Fermé", "032025") == "Repris d'Access · sans effectifs"
    assert empty_month_origin("Préparé", None) == "Créé automatiquement · sans effectifs"
    assert empty_month_origin("Fermé", "SME-202601") == "Clôturé · sans effectifs"


def test_arrows_skip_empty_months_but_keep_work_month():
    from sme_gend.services.sme_month_listing import navigable_months, neighbour_month
    counts = {"2025-03": 0, "2026-06": 0, "2026-09": 5702, "2026-10": 5705, "2026-11": 0, "2026-12": 0}
    months = navigable_months(list(counts), career_counts=counts, archives={"2025-03"}, work_month="2026-10")
    assert months == ["2025-03", "2026-09", "2026-10"]
    assert neighbour_month(months, "2026-10", +1) is None                # pas de saut vers novembre vide
    assert neighbour_month(months, "2026-10", -1) == "2026-09"
    assert neighbour_month(months, "2026-11", -1) == "2026-10"           # depuis un mois vide consulté
    assert neighbour_month(months, "2026-09", -1) == "2025-03"
    # Après clôture : novembre devient le mois de travail, il redevient parcourable.
    assert "2026-11" in navigable_months(list(counts), career_counts=counts, work_month="2026-11")
    assert navigable_months(["2026-11"], career_counts=None, work_month=None) == ["2026-11"]
