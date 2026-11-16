"""Compagnie RG : brigades et pelotons (PSIG) rattachables ; escadron, groupement, poste refusés."""
from copy import deepcopy

import pytest

from sme_gend.services.liste_present_rg_template import is_company_member
from sme_gend.services.presents_organization import OrganizationDraft, Unit


def _draft():
    units = {
        1: Unit(1, 10, "COMPAGNIE DE GENDARMERIE TERRITORIALE BRAZZAVILLE 1"),
        2: Unit(2, 10, "PELOTON DE SURVEILLANCE ET D'INTERVENTION DE LA GENDARMERIE BZV-1"),
        3: Unit(3, 10, "BRIGADE TERRITORIALE DE BACONGO"),
        4: Unit(4, 10, "ESCADRON DE GENDARMERIE MOBILE D'OLLOMBO"),
        5: Unit(5, 10, "POSTE DE LOUINGUI"),
    }
    return OrganizationDraft({10: ("RG-BZV", "REGION")}, units, [10], [1, 2, 3, 4, 5])


@pytest.mark.parametrize("label, member", [
    ("BRIGADE TERRITORIALE DE BACONGO", True),
    ("BRIGADE DE RECHERCHE COMPAGNIE DE GENDARMERIE TERRITORIALE BRAZZAVILLE 1", True),
    ("PELOTON DE SURVEILLANCE ET D'INTERVENTION DE LA GENDARMERIE BZV-1", True),
    ("PSIG MINDOULI", True),
    ("ESCADRON DE GENDARMERIE MOBILE D'OLLOMBO", False),
    ("GROUPEMENT TERRITORIALE DE GENDARMERIE D'OLLOMBO", False),
    ("POSTE DE LOUINGUI", False),
])
def test_company_members(label, member):
    assert is_company_member(label) is member


def test_peloton_and_brigade_attach_to_company():
    original = _draft()
    draft = deepcopy(original)
    for uid in (2, 3):
        draft.move(("unit", uid), ("unit", 1), "on", "attach")
    draft.validate(original)
    assert draft.units[2].parent == 1 and draft.units[3].parent == 1


@pytest.mark.parametrize("uid", [4, 5])
def test_other_units_are_refused(uid):
    draft = _draft()
    with pytest.raises(ValueError, match="brigade ou un peloton"):
        draft.move(("unit", uid), ("unit", 1), "on", "attach")
