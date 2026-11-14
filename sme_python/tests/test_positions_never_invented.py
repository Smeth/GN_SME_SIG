"""Positions : seules celles du référentiel (fichier Access) sont utilisées ; aucune n'est créée."""
from types import SimpleNamespace
from unittest.mock import Mock

from sme_gend.services.mysql_ref_etl import RefEtlCache, resolve_carriere_fk_ids
from sme_gend.services.position_codes import is_present_label, same_position
from sme_gend.services.temporal_events import _resolve_position_label


def _cache():
    cache = RefEtlCache()
    for rid, label in ((1, "Présent"), (19, "StageInterne"), (14, "Mission")):
        cache.padmin_by_libelle[label.casefold()] = rid
        cache.padmin_libelle_by_id[rid] = label
    return cache


def _row(position):
    return SimpleNamespace(structure=None, grade=None, position_admin=position, fonction=None,
                           subdivision_arme=None)


def test_variant_spelling_is_linked_to_the_existing_position():
    cur = Mock()
    assert resolve_carriere_fk_ids(cur, _cache(), _row("Stage interne"))["position_admin_id"] == 19
    assert resolve_carriere_fk_ids(cur, _cache(), _row("En mission"))["position_admin_id"] == 14


def test_unknown_position_is_never_created_by_a_save():
    cur = Mock()
    fk = resolve_carriere_fk_ids(cur, _cache(), _row("CongéExp"), auto_create=True)
    assert fk["position_admin_id"] is None
    assert not any("ref_position_admin" in str(c.args[0]) for c in cur.execute.call_args_list)


def test_access_import_may_add_a_position_coming_from_the_file():
    cur = Mock()
    cur.fetchone.return_value = (77,)
    fk = resolve_carriere_fk_ids(cur, _cache(), _row("Punis"), auto_create=True, create_missing_position=True)
    assert fk["position_admin_id"] == 77


def test_projection_writes_the_referential_spelling():
    cur = Mock()
    cur.fetchone.return_value = None
    cur.fetchall.return_value = [(19, "StageInterne"), (1, "Présent")]
    assert _resolve_position_label(cur, "Stage interne") == ("StageInterne", 19)
    cur.fetchall.return_value = [(1, "Présent")]
    assert _resolve_position_label(cur, "Prison MA") == ("Prison MA", None)


def test_position_comparisons_use_codes():
    assert same_position("Stage interne", "StageInterne")
    assert same_position("En mission", "Mission")
    assert not same_position("Mission", "Malade")
    assert is_present_label("Present") and is_present_label("Présent au corps")
    assert not is_present_label("Détaché")
