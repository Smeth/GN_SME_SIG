"""Projection datée : un retour automatique ne doit pas écraser une position survenue pendant l'activité."""
from datetime import date

from sme_gend.services.temporal_events import choose_position


def _sorted(events):
    return sorted(events, key=lambda e: (e[1], e[3]), reverse=True)


def test_desertion_during_stage_is_not_overridden_by_stage_end_return():
    # Cas réel : stage interne du 01/10 au 31/10, désertion le 12/10.
    events = _sorted([
        ("Présent", date(2026, 10, 1), None, 818, None),
        ("StageInterne", date(2026, 10, 1), date(2026, 10, 31), 819, "sgi:auto:parcours_stage:1318"),
        ("Présent", date(2026, 10, 31), None, 821, "sgi:auto:stage_end:11385:INTERNE:2026-10-31"),
        ("Déserteur", date(2026, 10, 12), None, 878, "sgi:auto:agent_desertion:234"),
    ])
    assert choose_position(events, date(2026, 10, 31)) == "Déserteur"


def test_stage_end_return_applies_when_agent_still_in_stage():
    events = _sorted([
        ("Présent", date(2026, 10, 1), None, 818, None),
        ("StageInterne", date(2026, 10, 1), date(2026, 10, 30), 819, "sgi:auto:parcours_stage:1318"),
        ("Présent", date(2026, 10, 31), None, 821, "sgi:auto:stage_end:11385:INTERNE:2026-10-31"),
    ])
    assert choose_position(events, date(2026, 10, 15)) == "StageInterne"
    assert choose_position(events, date(2026, 10, 31)) == "Présent"


def test_legacy_stage_label_still_recognised_by_stage_end_return():
    events = _sorted([
        ("Stage interne", date(2026, 10, 1), date(2026, 10, 30), 2, "sgi:auto:parcours_stage:7"),
        ("Présent", date(2026, 10, 31), None, 3, "sgi:auto:stage_end:9:INTERNE:2026-10-31"),
    ])
    assert choose_position(events, date(2026, 10, 31)) == "Présent"


def test_activity_return_applies_only_to_its_own_activity():
    mission = ("Mission", date(2026, 10, 3), None, 10, "sgi:auto:agent_mission:55")
    back = ("Présent", date(2026, 10, 20), None, 11, "sgi:auto:activity_return:agent_mission:55")
    assert choose_position(_sorted([mission, back]), date(2026, 10, 31)) == "Présent"
    malade = ("Malade", date(2026, 10, 10), None, 12, "sgi:auto:agent_malade:8")
    assert choose_position(_sorted([mission, back, malade]), date(2026, 10, 31)) == "Malade"


def test_later_manual_change_still_wins():
    events = _sorted([
        ("Déserteur", date(2026, 10, 12), None, 1, "sgi:auto:agent_desertion:1"),
        ("Présent", date(2026, 10, 25), None, 2, None),
    ])
    assert choose_position(events, date(2026, 10, 31)) == "Présent"
