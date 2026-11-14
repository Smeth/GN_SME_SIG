from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace

import pytest
from test_restore_mysql import isolated_mysql


def prepare(isolated_mysql, monkeypatch):
    from sme_gend.repositories.mysql_common import ensure_mysql_schema
    from sme_gend.services.presents_organization import PresentsOrganizationService
    settings, connect, params = isolated_mysql
    settings = replace(settings, mysql_view_mois='2026-09')
    monkeypatch.setattr('sme_gend.config.get_settings', lambda: settings)
    monkeypatch.setattr('sme_gend.services.auth_guard.session_has_permission', lambda _: True)
    monkeypatch.setattr('sme_gend.services.action_permissions.assert_any_permission', lambda *a: None)
    monkeypatch.setattr('sme_gend.services.auth_context.resolve_write_actor', lambda actor=None: 'test_admin')
    monkeypatch.setattr('sme_gend.services.auth_context.resolve_audit_actor', lambda: 'test_admin')
    monkeypatch.setattr('sme_gend.services.sme_editing_policy.load_sme_context', lambda: SimpleNamespace(mois_actif='2026-09'))
    ensure_mysql_schema(settings)
    with connect(**params) as conn:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO ref_structure(id,code,designation,ordre_tri) VALUES(101,'RG-A','Region A',1),(102,'RG-B','Region B',2)")
            cur.execute("INSERT IGNORE INTO ref_subdivision_noeud(id,parent_id,code,libelle) VALUES(1,NULL,'ROOT','Root')")
            cur.execute("INSERT INTO ref_subdivision_noeud(id,parent_id,code,libelle) VALUES(501,1,'U','U'),(502,501,'D','D'),(503,502,'T','T'),(504,502,'T2','T2'),(505,502,'T3','T3')")
            cur.execute("INSERT INTO ref_subdivision_arme(id,structure_id,noeud_feuille_id,libelle,ordre_tri,actif) VALUES"
                        "(601,101,503,'COMPAGNIE DE GENDARMERIE TERRITORIALE A',1,1),"
                        "(602,101,504,'BRIGADE TERRITORIALE B',2,1),"
                        "(603,101,505,'BRIGADE TERRITORIALE C',3,1)")
            cur.execute("INSERT INTO sme_periode(id,annee_mois,date_dernier_jour_mois,statut) VALUES"
                        "(901,'2026-09','2026-09-30','Ouvert'),(902,'2026-08','2026-08-31','Fermé')")
            cur.execute("INSERT INTO agent(id,legacy_access_id) VALUES(901,'test-901')")
            cur.execute("INSERT INTO carriere_situation(id,agent_id,sme_periode_id,structure_id,structure_code,subdivision_arme_id,subdivision_arme_libelle,est_actuelle) VALUES"
                        "(901,901,901,101,'RG-A',602,'BRIGADE TERRITORIALE B',1),"
                        "(902,901,902,101,'RG-A',602,'BRIGADE TERRITORIALE B',0)")
    return PresentsOrganizationService(settings), connect, params


def test_links_order_and_month_assignment_are_saved_together(isolated_mysql, monkeypatch):
    from sme_gend.services.layout_config_service import LayoutConfigService
    service, connect, params = prepare(isolated_mysql, monkeypatch)
    snapshot = service.load()
    draft = deepcopy(snapshot.draft)
    draft.move(('unit', 602), ('unit', 601), 'on', 'attach')
    draft.move(('unit', 601), ('structure', 102), 'on', 'attach')
    assert service.save(snapshot, draft)
    after = service.load()
    assert after.draft.units[602].parent == 601
    assert after.draft.units[602].structure_id == 102
    cfg = LayoutConfigService(service.settings).load(read_only=True)
    section = next(s for s in cfg.sections if s.structure_code == 'RG-B')
    assert section.subdivision_parents == {'BRIGADE TERRITORIALE B': 'COMPAGNIE DE GENDARMERIE TERRITORIALE A'}
    with connect(**params) as conn:
        with conn.cursor() as cur:
            cur.execute('SELECT id,structure_id,structure_code FROM carriere_situation ORDER BY id')
            assert cur.fetchall() == ((901,102,'RG-B'),(902,101,'RG-A'))
            cur.execute("SELECT COUNT(*) FROM audit_journal WHERE action='organization_saved'")
            assert cur.fetchone()[0] == 1


def test_failure_after_reference_updates_rolls_back_everything(isolated_mysql, monkeypatch):
    from sme_gend.services.layout_config_service import LayoutConfigService
    service, connect, params = prepare(isolated_mysql, monkeypatch)
    snapshot = service.load()
    draft = deepcopy(snapshot.draft)
    draft.move(('unit', 602), ('unit', 601), 'on', 'attach')
    def fail(*args):
        raise RuntimeError('synthetic layout save failure')
    monkeypatch.setattr(LayoutConfigService, 'save', fail)
    with pytest.raises(RuntimeError, match='synthetic'):
        service.save(snapshot, draft)
    after = service.load()
    assert after.revision == snapshot.revision
    assert after.draft == snapshot.draft


def test_concurrent_edit_is_refused_before_overwriting(isolated_mysql, monkeypatch):
    from sme_gend.repositories.reference_write_guard import ReferenceConflictError
    service, connect, params = prepare(isolated_mysql, monkeypatch)
    snapshot = service.load()
    draft = deepcopy(snapshot.draft)
    draft.move(('unit', 602), ('unit', 601), 'on', 'attach')
    with connect(**params) as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE ref_subdivision_arme SET libelle='BRIGADE RENOMMEE' WHERE id=602")
    with pytest.raises(ReferenceConflictError):
        service.save(snapshot, draft)
    assert service.load().draft.units[602].parent is None


def test_period_closed_after_load_blocks_saving(isolated_mysql, monkeypatch):
    from sme_gend.repositories.reference_write_guard import ReferenceConflictError
    service, connect, params = prepare(isolated_mysql, monkeypatch)
    snapshot = service.load()
    with connect(**params) as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE sme_periode SET statut='Fermé' WHERE id=901")
    with pytest.raises(ReferenceConflictError):
        service.save(snapshot, deepcopy(snapshot.draft))


def test_already_closed_month_refuses_reference_assignment(isolated_mysql, monkeypatch):
    service, connect, params = prepare(isolated_mysql, monkeypatch)
    with connect(**params) as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE sme_periode SET statut='Fermé' WHERE id=901")
    snapshot = service.load()
    draft = deepcopy(snapshot.draft)
    draft.move(('unit', 602), ('unit', 601), 'on', 'attach')
    with pytest.raises(ValueError, match='clôturée'):
        service.save(snapshot, draft)
    assert service.load().draft.units[602].parent is None
