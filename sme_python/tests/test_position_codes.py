from sme_gend.services.position_codes import canonical_position_label, position_code


def test_mission_is_the_only_canonical_label_but_legacy_data_stays_recognized():
    assert canonical_position_label("En mission") == "Mission"
    assert position_code("En mission") == "mission"
    assert position_code("Mission") == "mission"


def test_missions_module_recognizes_legacy_mission_rows():
    from types import SimpleNamespace

    from sme_gend.ui.views.missions_view import _is_mission_row

    assert _is_mission_row(SimpleNamespace(position_admin="En mission"))
