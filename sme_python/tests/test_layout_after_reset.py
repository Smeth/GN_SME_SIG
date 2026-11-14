from unittest.mock import Mock

import pytest

from sme_gend.models.liste_layout import ListeLayoutConfig, SectionBlock
from sme_gend.repositories.reference_collection_guard import fingerprint
from sme_gend.services.layout_config_service import LayoutConfigService


@pytest.mark.parametrize('raw', [None, {}])
@pytest.mark.parametrize('read_only', [True, False])
def test_reset_sentinel_rebuilds_from_imported_structures_with_correct_version(monkeypatch, raw, read_only):
    monkeypatch.setattr('sme_gend.services.layout_write_guard.load_layout_payload', lambda _: raw)
    monkeypatch.setattr('sme_gend.services.shared_config_write.may_write_config', lambda _: True)
    monkeypatch.setattr('sme_gend.repositories.mysql_connection.has_import_transaction', lambda _: False)
    service = LayoutConfigService.__new__(LayoutConfigService)
    service._settings = object()
    default = ListeLayoutConfig(sections=[SectionBlock(id='auto-DPF', order=0, structure_code='DPF')])
    service.build_default_from_database = Mock(return_value=default)
    service.save = Mock()
    cfg = service.load(read_only=read_only)
    assert [section.structure_code for section in cfg.sections] == ['DPF']
    assert cfg.write_token == fingerprint(raw)
    assert service.save.call_count == (0 if read_only else 1)


def test_explicit_saved_empty_sections_are_not_overwritten(monkeypatch):
    monkeypatch.setattr('sme_gend.services.layout_write_guard.load_layout_payload', lambda _: {'sections': []})
    service = LayoutConfigService.__new__(LayoutConfigService)
    service._settings = object()
    service.build_default_from_database = Mock(side_effect=AssertionError('Overwrites an explicit layout'))
    assert service.load(read_only=True).sections == []
