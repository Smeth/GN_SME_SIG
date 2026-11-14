"""Réimport « en conservant les saisies » : seules les lignes d'un import sont retirées ou remplacées."""
from datetime import date
from unittest.mock import Mock

from sme_gend.services import month_purge_plan
from sme_gend.services.mysql_access_numerique_import import _has_manual_entry, import_desertions_from_access


def test_purge_of_imported_rows_targets_only_rows_with_an_import_lot(monkeypatch):
    source = month_purge_plan.__file__
    text = open(source, encoding="utf-8").read()
    assert "d.import_lot_id IS NOT NULL OR d.source_ligne_legacy IS NOT NULL" not in text
    assert 'pred += " AND d.import_lot_id IS NOT NULL"' in text


def test_manual_entry_check_needs_a_real_import_lot():
    cur = Mock()
    cur.fetchone.return_value = (1,)
    assert _has_manual_entry(cur, "agent_mission", 7, 13, None) is False  # sans lot : indistinguable
    assert _has_manual_entry(cur, "agent_mission", 7, 13, 42) is True
    sql, params = cur.execute.call_args.args
    assert "import_lot_id IS NULL" in sql and params == (7, 13)


def test_access_row_is_skipped_when_agent_has_a_manual_entry():
    cur = Mock()
    # _agent_id → agent 5 ; _has_manual_entry → une saisie existe.
    cur.fetchone.side_effect = [(5,), (1,)]
    n = import_desertions_from_access(
        cur, lambda q: ([("28775", date(2026, 10, 12))], None),
        sme_periode_id=13, import_lot_id=42, replace_all=False,
    )
    assert n == 0
    assert not any("INSERT INTO agent_desertion" in c.args[0] for c in cur.execute.call_args_list)
    delete = next(c.args[0] for c in cur.execute.call_args_list if c.args[0].startswith("DELETE"))
    assert "import_lot_id IS NOT NULL" in delete and "source_ligne_legacy" not in delete
