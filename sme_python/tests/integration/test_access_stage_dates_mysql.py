from datetime import date
import pytest
from test_restore_mysql import isolated_mysql,_lot7_dossier


def test_access_lot29_invalid_stage_dates_roll_back_the_period(isolated_mysql,monkeypatch):
    from sme_gend.repositories.mysql_connection import MySQLConnection,mysql_import_transaction
    from sme_gend.services.mysql_access_numerique_import import import_stages_from_access
    settings,connect,params,service,row=_lot7_dossier(isolated_mysql,monkeypatch)
    with connect(**params) as conn:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO ref_type_stage(code,libelle) VALUES('LOCAL','ORIGINAL LABEL') ON DUPLICATE KEY UPDATE libelle=VALUES(libelle)")
            cur.execute("INSERT INTO parcours_stage(agent_id,sme_periode_id,type_stage_code,date_debut,date_fin,nature_libelle) VALUES(1,1,'LOCAL','2026-09-02','2026-09-08','ORIGINAL STAGE')")
            cur.execute('SELECT * FROM parcours_stage ORDER BY id');original=cur.fetchall()
    # Une date incoh\u00e9rente ne bloque plus l'import ; une lecture Access en \u00e9chec, si :
    # la p\u00e9riode doit alors \u00eatre enti\u00e8rement annul\u00e9e.
    def failing_pull(query):
        raise ValueError('Lecture Access interrompue')
    with pytest.raises(ValueError,match='Lecture Access interrompue'):
        with mysql_import_transaction(settings):
            with MySQLConnection(settings).connect() as conn:
                with conn.cursor() as cur:
                    import_stages_from_access(cur,failing_pull,
                        mois='2026-09',sme_periode_id=1,import_lot_id=None)
    with connect(**params) as conn:
        with conn.cursor() as cur:
            cur.execute('SELECT * FROM parcours_stage ORDER BY id');assert cur.fetchall()==original
            cur.execute("SELECT libelle FROM ref_type_stage WHERE code='LOCAL'");assert cur.fetchone()==('ORIGINAL LABEL',)
