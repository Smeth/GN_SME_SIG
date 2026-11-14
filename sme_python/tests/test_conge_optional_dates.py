"""Congés : les dates sont facultatives (rattachement au mois SME sans date de début)."""
from datetime import date

import pytest
from PySide6.QtWidgets import QApplication

from sme_gend.repositories.mysql_agent_conge_repository import _conge_period_month
from sme_gend.ui.conge_edit_dialog import CongeEditDialog


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def test_dialog_accepts_a_leave_without_dates(app):
    dialog = CongeEditDialog(None, None, "42", sme_periode_mois="2026-10")
    dialog._on_ok()
    assert dialog.result() == dialog.DialogCode.Accepted
    values = dialog.values()
    assert values["date_debut"] is None and values["date_fin"] is None
    assert values["quota_jours"] is None and values["sme_mois"] == "2026-10"


def test_dialog_rejects_an_incomplete_date(app, monkeypatch):
    warnings = []
    monkeypatch.setattr("sme_gend.ui.conge_edit_dialog.QMessageBox.warning",
                        lambda *args: warnings.append(args[2]))
    dialog = CongeEditDialog(None, None, "42", sme_periode_mois="2026-10")
    dialog._debut._line.set_digits("1210")  # saisie interrompue : « 12/10/ »
    dialog._on_ok()
    assert dialog.result() != dialog.DialogCode.Accepted
    assert "invalide" in warnings[0]


def test_period_month_without_start_uses_sme_month():
    assert _conge_period_month(None, None, "2026-10") == "2026-10"
    assert _conge_period_month(None, date(2026, 11, 5), "2026-10") == "2026-10"
    assert _conge_period_month(date(2026, 9, 3), None, "2026-10") == "2026-09"
    with pytest.raises(ValueError):
        _conge_period_month(None, None, None)
    with pytest.raises(ValueError):
        _conge_period_month(date(2026, 10, 5), date(2026, 10, 1), "2026-10")
