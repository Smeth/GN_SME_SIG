from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

from sme_gend.config.settings import Settings


def test_month_import_does_not_recreate_source_calendar(monkeypatch):
    from sme_gend.services import mysql_bundle_import as module
    from sme_gend.services.mysql_ref_etl import RefEtlCache

    connection = MagicMock()
    connection.cursor.return_value.__enter__.return_value.fetchone.return_value = (7,)
    factory = Mock()
    factory.connect.return_value = connection
    connection.__enter__.return_value = connection
    monkeypatch.setattr(module, 'AccessConnection', lambda _: factory)
    monkeypatch.setattr(module, 'MySQLConnection', lambda _: factory)
    monkeypatch.setattr('sme_gend.repositories.mysql_common.ensure_mysql_schema', lambda _: None)
    monkeypatch.setattr('sme_gend.services.access_schema_probe.probe_access_schema', lambda _: [])
    monkeypatch.setattr('sme_gend.services.access_identity_map.read_identity_map', lambda _: {})
    monkeypatch.setattr('sme_gend.services.active_month_guard.period_state_write', lambda *a, **k: nullcontext())
    preserve = Mock()
    monkeypatch.setattr('sme_gend.services.active_month_guard.preserved_import_period', preserve)
    cache = RefEtlCache()
    monkeypatch.setattr(module, 'import_referentials_from_access', lambda *a: cache)
    rows = [SimpleNamespace(mois='2025-03', codsme='0325', statut='FERMEE'),
            SimpleNamespace(mois='2026-09', codsme='0926', statut=None)]
    monkeypatch.setattr(module, 'AccessSmeRepository', lambda _: SimpleNamespace(fetch_all=lambda: rows))
    settings = Settings(database_path=Path('unused'))
    module.copy_referentials_and_satellites_to_mysql(
        settings, settings, mois='2026-09', sme_periode_id=7, import_lot_id=1,
        sync_operational_tabs=False, include_agent_satellites=False,
    )
    preserve.assert_called_once_with(connection, '2026-09', codsme='0926', statut=None,
                                     selected_month='2026-09')
    assert cache.periode_by_ym == {'2026-09': 7}


def test_missing_consulted_period_cannot_enable_editing(monkeypatch):
    from sme_gend.services import sme_editing_policy as module
    module.invalidate_editing_state_cache()
    monkeypatch.setattr(module, 'load_sme_context', lambda: SimpleNamespace(mois_actif='2026-11'))
    repo = SimpleNamespace(table_exists=lambda: True, fetch_all=lambda: [])
    monkeypatch.setattr(module, 'SmeRepository', lambda _: repo)
    try:
        state = module.evaluate_editing_state(Settings(database_path=Path('unused')), view_mois='2026-09')
        assert state.locked
        assert 'absente' in state.detail
    finally:
        module.invalidate_editing_state_cache()


def test_no_work_month_after_reset_blocks_unscoped_editing(monkeypatch):
    from sme_gend.services import sme_editing_policy as module
    monkeypatch.setattr(module, 'load_sme_context', lambda: SimpleNamespace(mois_actif=''))
    state = module.evaluate_editing_state(Settings(database_path=Path('unused')))
    assert state.locked
    assert 'sans période' in state.detail


def test_calendar_database_error_is_not_reported_as_no_months(monkeypatch):
    import pytest
    from sme_gend.services.sme_workspace_service import SmeWorkspaceService
    factory = Mock()
    factory.connect.side_effect = OSError('synthetic offline database')
    monkeypatch.setattr('sme_gend.repositories.mysql_connection.MySQLConnection', lambda _: factory)
    service = SmeWorkspaceService.__new__(SmeWorkspaceService)
    service._settings = Settings(database_path=Path('unused'))
    with pytest.raises(OSError, match='offline'):
        service.list_mysql_months()
