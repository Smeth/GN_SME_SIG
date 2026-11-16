"""Après clôture : le mois suivant est proposé au remplissage (continuité)."""
from types import SimpleNamespace
from unittest.mock import MagicMock

from PySide6.QtCore import QDate
from PySide6.QtWidgets import QApplication, QMessageBox


def _app():
    return QApplication.instance() or QApplication([])


def test_fill_dialog_is_preset_on_closed_and_new_month():
    _app()
    from sme_gend.ui.month_fill_dialog import MonthFillDialog
    dialog = MonthFillDialog(None, object(), [("2026-10", 5705), ("2026-09", 5702)],
                             source="2026-10", target="2026-11")
    assert dialog._source.currentData() == "2026-10"
    assert dialog._target.date() == QDate(2026, 11, 1)


def test_closure_message_offers_fill_and_opens_it(monkeypatch):
    _app()
    from sme_gend.ui.views import sme_workflow_panel as panel
    monkeypatch.setattr("sme_gend.services.month_fill.can_fill_month", lambda: True)
    seen = {}

    def fake_exec(box):
        seen["text"] = box.text()
        seen["buttons"] = [b.text() for b in box.buttons()]
        box_button = next(b for b in box.buttons() if b.text().startswith("Remplir"))
        box.clickedButton = lambda: box_button
        return 0

    monkeypatch.setattr(QMessageBox, "exec", fake_exec)
    run = MagicMock(return_value=True)
    monkeypatch.setattr("sme_gend.ui.month_fill_dialog.run_month_fill_dialog", run)
    fake = SimpleNamespace(_settings="S", _trigger_after_workflow=MagicMock())
    panel.SmeWorkflowPanel._offer_month_fill_after_closure(fake, None, "2026-10", "2026-11", ["Mois clôturé"])
    assert "ne contient pas encore les effectifs" in seen["text"]
    assert "Remplir « 2026-11 » maintenant…" in seen["buttons"] and "Plus tard" in seen["buttons"]
    run.assert_called_once_with(None, "S", source="2026-10", target="2026-11")
    fake._trigger_after_workflow.assert_called_once()
