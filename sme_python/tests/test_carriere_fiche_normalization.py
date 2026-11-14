"""Fiches punition / mise en route : une seule normalisation en lecture, écriture et contrôle."""
from datetime import date

from sme_gend.repositories.mysql_numerique_repository import _mise_route_detail, _punition_detail


def test_punition_motif_falls_back_to_obs_only_when_never_saved():
    assert _punition_detail(None, None, None, "ancien motif").motif == "ancien motif"
    # Motif vidé volontairement ('') : l'ancien « Obs » ne réapparaît pas.
    assert _punition_detail(None, "", None, "ancien motif").motif is None
    assert _punition_detail(None, "nouveau", None, "ancien motif").motif == "nouveau"


def test_punition_normalization_is_idempotent():
    typed = _punition_detail("  Salle   d'arrêt ", " Absence ", "10  jours", None)
    assert typed.lieu_detention == "Salle d'arrêt" and typed.peine == "10 jours"
    # Ce qui est relu en base après l'enregistrement est identique à ce qui a été renvoyé.
    assert _punition_detail(typed.lieu_detention, typed.motif, typed.peine, "obs") == typed


def test_mise_route_normalization_is_idempotent():
    typed = _mise_route_detail(" GGF   Brazzaville ", "2026-10-12", " NS 12 ", " obs ")
    assert typed.destination == "GGF Brazzaville" and typed.date_mise_route == date(2026, 10, 12)
    assert _mise_route_detail(typed.destination, typed.date_mise_route, typed.reference,
                              typed.observation) == typed
