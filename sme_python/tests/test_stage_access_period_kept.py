"""Stages : le texte de période d'Access est conservé à part et affiché quand les dates sont inconnues."""
import inspect
from datetime import date
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from sme_gend.models.numerique_satellite import StageDetail
from sme_gend.services.mysql_access_numerique_import import import_stages_from_access
from sme_gend.services.stage_period_text import stage_display_period


def test_import_keeps_access_text_apart_from_observation():
    cur = Mock()
    cur.fetchone.return_value = (42,)
    text = "DU 07/09/2026 AU 18/02/2027"
    import_stages_from_access(cur, lambda q: ([(42, "STAGE", "LIEU", text)], None),
                              mois="2026-09", sme_periode_id=9, import_lot_id=None)
    inserts = [c for c in cur.execute.call_args_list if "INSERT INTO parcours_stage" in c.args[0]]
    assert inserts and all("periode_access" in c.args[0] for c in inserts)
    for call in inserts:
        values = call.args[1]
        assert values[3:5] == (date(2026, 9, 7), date(2027, 2, 18))
        assert values[7] is None and values[8] == text


def test_stage_save_never_writes_the_period_into_observation(monkeypatch):
    from sme_gend.repositories import mysql_numerique_repository as module

    cur = Mock()
    cur.fetchall.return_value = [("DU 07/09/2026 AU 18/02/2027", "note utilisateur")]
    conn = SimpleNamespace(cursor=lambda: SimpleNamespace(__enter__=lambda s: cur, __exit__=lambda *a: None))

    class _Ctx:
        def __enter__(self):
            return SimpleNamespace(cursor=lambda: _CurCtx())

        def __exit__(self, *a):
            return None

    class _CurCtx:
        def __enter__(self):
            return cur

        def __exit__(self, *a):
            return None

    repo = module.MySQLNumeriqueRepository.__new__(module.MySQLNumeriqueRepository)
    repo._settings = SimpleNamespace()
    repo._connect = lambda **kw: _Ctx()
    repo._agent_id = lambda c, k: 5
    repo._periode_id = lambda c: 13
    monkeypatch.setattr(module, "checked_target", lambda *a, **kw: None)
    detail = StageDetail("Formation", "Centre", "07/09/2026 — 18/02/2027")
    inspect.unwrap(module.MySQLNumeriqueRepository.upsert_stage)(
        repo, "42", detail, type_code="INTERNE", date_debut="07/09/2026", date_fin="18/02/2027")
    insert = next(c for c in cur.execute.call_args_list if "INSERT INTO parcours_stage" in c.args[0])
    values = insert.args[1]
    # observation et texte Access de la ligne remplacée sont reportés, jamais la période saisie.
    assert values[8] == "note utilisateur" and values[9] == "DU 07/09/2026 AU 18/02/2027"
    assert "07/09/2026 — 18/02/2027" not in values


def test_stage_update_does_not_touch_observation(monkeypatch):
    from sme_gend.repositories import mysql_numerique_repository as module

    cur = Mock()

    class _Ctx:
        def __enter__(self):
            return SimpleNamespace(cursor=lambda: _CurCtx())

        def __exit__(self, *a):
            return None

    class _CurCtx:
        def __enter__(self):
            return cur

        def __exit__(self, *a):
            return None

    repo = module.MySQLNumeriqueRepository.__new__(module.MySQLNumeriqueRepository)
    repo._settings = SimpleNamespace()
    repo._connect = lambda **kw: _Ctx()
    repo._agent_id = lambda c, k: 5
    repo._periode_id = lambda c: 13
    monkeypatch.setattr(module, "checked_target", lambda *a, **kw: 77)
    inspect.unwrap(module.MySQLNumeriqueRepository.upsert_stage)(
        repo, "42", StageDetail("F", "L", "x"), type_code="LOCAL", date_debut="01/10/2026")
    sql = cur.execute.call_args_list[-1].args[0]
    assert sql.startswith("UPDATE parcours_stage") and "observation" not in sql and "periode_access" not in sql


@pytest.mark.parametrize("debut,fin,texte,expected", [
    # Dates de repli du mois (1er → dernier jour) : le texte Access est montré.
    (date(2026, 10, 1), date(2026, 10, 31), "2026-2027", "2026-2027"),
    (date(2026, 9, 1), date(2026, 9, 30), "15/07/2025 au 15/02/2026", "15/07/2025 au 15/02/2026"),
    # Fin absente car texte incohérent : le texte est montré.
    (date(2025, 7, 15), None, "15/07/2025 au 15/02/2025", "15/07/2025 au 15/02/2025"),
    # Vraies dates : affichées en jj/mm/aaaa.
    (date(2026, 9, 7), date(2027, 2, 18), "DU 07/09/2026 AU 18/02/2027", "07/09/2026 — 18/02/2027"),
    ("2026-09-07", "2027-02-18", None, "07/09/2026 — 18/02/2027"),
    (None, None, None, None),
])
def test_display_rule(debut, fin, texte, expected):
    assert stage_display_period(debut, fin, texte) == expected


@pytest.mark.parametrize("ddf,expected", [
    ("DU 07/09/2026 AU 18/02/2027", ("07/09/2026", "18/02/2027")),
    ("07/09/2026 — 18/02/2027", ("07/09/2026", "18/02/2027")),
    ("2026-2027", ("", "")),
    ("ANCIEN TEXTE LIBRE", ("", "")),
    ("15/07/2025 au 15/02/2025", ("15/07/2025", "")),
])
def test_stage_form_reads_free_text_period(ddf, expected):
    from sme_gend.ui.views.stages_view import _parse_stage_dates
    assert _parse_stage_dates(StageDetail("N", "L", ddf)) == expected
