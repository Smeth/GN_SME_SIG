"""Changer de période : les mois sans effectifs sont masqués par défaut, une case les réaffiche."""
from types import SimpleNamespace

from PySide6.QtWidgets import QApplication, QCheckBox, QDialog, QTableWidget

from sme_gend.models.sme_row import SmeRow
from sme_gend.ui import shell_window as shell


class _Workspace:
    def __init__(self, settings):
        pass

    def list_closed_months(self):
        return ["2025-03", "2026-09"]

    def list_mysql_months(self):
        return ["2025-03", "2026-06", "2026-09", "2026-10", "2026-11"]

    def month_career_counts(self):
        return {"2025-03": 0, "2026-06": 0, "2026-09": 5702, "2026-10": 5705, "2026-11": 0}


class _Repo:
    def __init__(self, settings):
        pass

    def table_exists(self):
        return True

    def fetch_all(self):
        return [SmeRow("032025", "2025-03", "Fermé"), SmeRow("", "2026-06", "Préparé"),
                SmeRow("2026-09", "2026-09", "Fermé"), SmeRow("SME-202610", "2026-10", "Ouvert"),
                SmeRow("", "2026-11", "Préparé")]


def test_empty_months_hidden_until_checkbox(monkeypatch):
    QApplication.instance() or QApplication([])
    import sme_gend.repositories.sme_repository as sme_repository
    import sme_gend.services.sme_month_closure as closure
    import sme_gend.services.sme_workspace_service as workspace
    import sme_gend.config.sme_context as sme_context

    monkeypatch.setattr(workspace, "SmeWorkspaceService", _Workspace)
    monkeypatch.setattr(sme_repository, "SmeRepository", _Repo)
    monkeypatch.setattr(closure, "find_archive_for_month", lambda ym: None)
    monkeypatch.setattr(closure, "list_months_from_archives", lambda: [])
    monkeypatch.setattr(sme_context, "is_mois_ferme", lambda ym: False)
    monkeypatch.setattr(shell, "load_sme_context", lambda: SimpleNamespace(mois_actif="2026-10"))
    seen = {}

    def fake_exec(dialog):
        table = dialog.findChild(QTableWidget)
        box = dialog.findChild(QCheckBox)
        rows = {table.item(r, 0).text(): r for r in range(table.rowCount())}
        seen["visible"] = sorted(m for m, r in rows.items() if not table.isRowHidden(r))
        seen["state"] = {m: table.item(r, 4).text() for m, r in rows.items()}
        seen["box"] = box.text()
        box.setChecked(True)
        seen["all"] = sorted(m for m, r in rows.items() if not table.isRowHidden(r))
        return 0

    monkeypatch.setattr(QDialog, "exec", fake_exec)
    from PySide6.QtWidgets import QWidget

    fake_self = QWidget()  # parent Qt réel du dialogue ; seuls les attributs lus sont fournis
    fake_self._settings = object()
    fake_self._operational_mois = lambda: "2026-10"
    fake_self._display_mois = lambda: "2026-10"
    fake_self._consultation_mois = None
    shell.ShellWindow._on_months_overview_dialog(fake_self)

    assert seen["visible"] == ["2026-09", "2026-10", "2026-11"]
    assert seen["box"] == "Afficher aussi les mois sans effectifs (2)"
    assert seen["all"] == ["2025-03", "2026-06", "2026-09", "2026-10", "2026-11"]
    assert seen["state"]["2025-03"] == "Repris d'Access · sans effectifs"
    assert seen["state"]["2026-06"] == "Créé automatiquement · sans effectifs"
