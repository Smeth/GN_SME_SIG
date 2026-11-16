"""Fiche personnel : la position annonce ses informations complémentaires, et aucun refus n'est muet."""
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from sme_gend.services import padmin_satellite_apply as apply
from sme_gend.services.padmin_satellite_apply import position_extra_fields_hint


@pytest.mark.parametrize("new, expected", [
    ("Détaché", "DateDet *, Autorite *, Lieu, RefNds"),
    ("Mission", "Nature *, LieuMission, Refnds, DateDepart"),
    ("Malade", "DateConstat, Pathologie, Obs (tous facultatifs)"),
    ("StageInterne", "Naturestage *, LieuStage"),
    ("StageEx", "Naturestage *, LieuStage"),
    ("Punis", "LieuDeten, motif, Peine"),
    ("Inst Mise Route", "OBS"),
    ("Déserteur", "Date de désertion"),
    ("CongéAdmin", "fiche de congé"),
])
def test_each_position_announces_the_fields_asked_on_save(new, expected):
    text = position_extra_fields_hint("Présent", new)
    assert text.startswith("En choisissant cette position, une fenêtre demandera") and expected in text


def test_no_hint_when_nothing_will_be_asked():
    assert position_extra_fields_hint("Mission", "Présent") == ""
    assert position_extra_fields_hint("Détaché", "Détaché") == ""          # même famille : rien redemandé


def test_missing_link_key_explains_why_nothing_was_saved(monkeypatch):
    warning = MagicMock()
    monkeypatch.setattr(apply.QMessageBox, "warning", warning)
    row = SimpleNamespace(satellite_join_key=lambda: "", noms="AGENT")
    assert apply.prompt_satellite_for_row(None, object(), row, old_padmin="Présent", new_padmin="Mission") is False
    warning.assert_called_once()
    assert "identifiant de liaison" in warning.call_args.args[2] and "Rien n'a été enregistré" in warning.call_args.args[2]
