"""Un changement de position simple ne doit pas être annulé par une activité commencée plus tard."""
from datetime import date
from unittest.mock import Mock

from sme_gend.services.temporal_events import choose_position, plain_change_start


def _cursor(latest):
    cur = Mock()
    cur.fetchone.return_value = (latest,)
    return cur


def test_change_is_dated_first_of_month_without_later_activity():
    assert plain_change_start(_cursor(None), 5, "2026-11") == date(2026, 11, 1)
    assert plain_change_start(_cursor(date(2026, 9, 3)), 5, "2026-11") == date(2026, 11, 1)


def test_change_after_mid_month_desertion_sticks():
    start = plain_change_start(_cursor(date(2026, 11, 10)), 5, "2026-11")
    assert start == date(2026, 11, 10)
    events = sorted([
        ("Déserteur", date(2026, 11, 10), None, 1, "sgi:auto:agent_desertion:9"),
        ("Présent", start, None, 2, None),  # saisi après : id plus grand
    ], key=lambda e: (e[1], e[3]), reverse=True)
    assert choose_position(events, date(2026, 11, 30)) == "Présent"
    # Le mois précédent n'est pas touché.
    assert choose_position(events, date(2026, 10, 31)) is None
