from datetime import date
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtWidgets import QApplication

from sme_gend.config.settings import Settings
from sme_gend.models.liste_generale import ListeGeneraleRow
from sme_gend.services import bulk_conge
from sme_gend.services import temporal_events
from sme_gend.ui.views.edition_sme_view import EditionSmeView


def _row(row_id: str, join_id: str | None = None) -> ListeGeneraleRow:
    return ListeGeneraleRow(
        id=row_id,
        noms=f"Agent {row_id}",
        date_naissance=None,
        lieu_naissance=None,
        grade="MDL",
        date_grade=None,
        date_service=None,
        ndecision=None,
        matricule_militaire=None,
        matricule_solde=None,
        position_admin="Présent",
        fonction=None,
        subdivision_arme=None,
        diplome=None,
        date_obtention=None,
        structure="U001",
        obs=None,
        ordre_tri=None,
        presseance=None,
        access_join_id=join_id if join_id is not None else f"LEG-{row_id}",
    )


@pytest.fixture
def bulk_dependencies(monkeypatch):
    writes = []

    class Events:
        def __init__(self, _settings):
            pass

        def add_conge(self, key, **values):
            writes.append((key, values))
            if key == "LEG-2":
                raise RuntimeError("Écriture refusée")

    monkeypatch.setattr(
        "sme_gend.services.agent_dossier_events_service.AgentDossierEventsService",
        Events,
    )
    monkeypatch.setattr(
        "sme_gend.services.sme_editing_policy.evaluate_editing_state_for_settings",
        lambda _settings: SimpleNamespace(locked=False),
    )

    @contextmanager
    def position_scope(_settings, _row):
        yield SimpleNamespace(handled=True)

    monkeypatch.setattr(temporal_events, "position_edit", position_scope)
    return writes


def test_bulk_conge_applies_same_period_and_reports_row_errors(bulk_dependencies):
    values = {
        "type_code": "ADMIN",
        "date_debut": date(2026, 11, 12),
        "date_fin": date(2026, 11, 16),
        "observation": "Congé groupé",
        "sme_mois": "2026-11",
    }

    result = bulk_conge.add_bulk_conge(
        object(), [_row("1"), _row("2")], values
    )

    assert result.added == 1
    assert result.errors == ["Agent 2 : Écriture refusée"]
    assert result.successful_row_ids == {"1"}
    assert bulk_dependencies == [
        ("LEG-1", {**values, "quota_jours": 5}),
        ("LEG-2", {**values, "quota_jours": 5}),
    ]


def test_bulk_conge_skips_duplicate_rows_and_requires_valid_dates(bulk_dependencies):
    duplicate_rows = [_row("1", "LEG-X"), _row("2", "LEG-X")]
    result = bulk_conge.add_bulk_conge(
        object(),
        duplicate_rows,
        {
            "type_code": "ADMIN",
            "date_debut": date(2026, 11, 12),
            "date_fin": date(2026, 11, 12),
        },
    )
    assert result.added == 1
    assert result.duplicate_agents == 1
    assert result.successful_row_ids == {"1", "2"}
    assert len(bulk_dependencies) == 1

    with pytest.raises(ValueError, match="Type et dates"):
        bulk_conge.add_bulk_conge(
            object(),
            [_row("3")],
            {
                "type_code": "ADMIN",
                "date_debut": date(2026, 11, 13),
                "date_fin": date(2026, 11, 12),
            },
        )


def test_bulk_conge_does_not_set_a_scheduled_return_position(monkeypatch, bulk_dependencies):
    entered = []

    @contextmanager
    def position_scope(_settings, _row):
        entered.append(True)
        yield SimpleNamespace(handled=True)

    monkeypatch.setattr(temporal_events, "position_edit", position_scope)
    result = bulk_conge.add_bulk_conge(
        object(),
        [_row("1")],
        {
            "type_code": "ADMIN",
            "date_debut": date(2026, 11, 12),
            "date_fin": date(2026, 11, 12),
        },
    )

    assert result.added == 1
    assert entered == [True]


def test_temporal_return_baseline_uses_existing_position():
    before = SimpleNamespace(position_admin="Mission")
    assert temporal_events._return_baseline(
        SimpleNamespace(before=before)
    ) == "Mission"
    assert temporal_events._return_baseline(None) == "Présent"


def test_activities_without_an_end_date_remain_open():
    assert not temporal_events._automatic_return_for_activity("agent_conge", None)
    assert not temporal_events._automatic_return_for_activity("agent_mission", None)
    assert not temporal_events._automatic_return_for_activity("parcours_stage", None)
    assert not temporal_events._automatic_return_for_activity("agent_conge", date(2026, 11, 12))
    assert temporal_events._position_event_end("agent_mission", None, None) is None
    assert temporal_events._position_event_end("agent_mission", date(2026, 11, 12), None) == date(2026, 11, 12)
    assert temporal_events._position_event_end(
        "agent_conge", date(2026, 11, 12), None
    ) == date(2026, 11, 12)
    assert temporal_events._position_event_end(
        "agent_conge", date(2026, 11, 12), date(2026, 11, 20)
    ) == date(2026, 11, 20)


def test_conge_action_is_available_in_bulk_menu():
    app = QApplication.instance() or QApplication([])
    view = EditionSmeView(Settings(database_path=Path("unused")))
    try:
        action_labels = [action.text() for action in view._btn_bulk_menu.menu().actions()]
        assert any(label.startswith("Ajouter un congé") for label in action_labels)
    finally:
        view.close()
        app.processEvents()
