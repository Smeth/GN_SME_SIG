from datetime import date, datetime
from unittest.mock import Mock

import pytest

from sme_gend.services.mysql_access_numerique_import import import_stages_from_access


@pytest.mark.parametrize('text,expected', [
    ('07/09/2026 \u2014 17/09/2026', (date(2026,9,7),date(2026,9,17))),
    ('07/09/2026 - 17/09/2026', (date(2026,9,7),date(2026,9,17))),
    ('07/09/2026 au 17/09/2026', (date(2026,9,7),date(2026,9,17))),
    ('28/08/2026 \u2014 04/10/2026', (date(2026,8,28),date(2026,10,4))),
    ('ANCIEN TEXTE LIBRE', (date(2026,9,1),date(2026,9,30))),
    ('07/09/2026', (date(2026,9,1),date(2026,9,30))),
    (None, (date(2026,9,1),date(2026,9,30))),
])
def test_stage_dates_roundtrip_and_legacy_fallback(text,expected):
    cur=Mock();cur.fetchone.return_value=(42,)
    counts=import_stages_from_access(cur,lambda query: ([(42,'STAGE','LIEU',text)],None),
        mois='2026-09',sme_periode_id=9,import_lot_id=None)
    inserts=[call.args[1] for call in cur.execute.call_args_list if 'INSERT INTO parcours_stage' in call.args[0]]
    assert len(inserts)==3
    assert {row[2] for row in inserts}=={'LOCAL','EXTERIEUR','INTERNE'}
    assert all(row[3:5]==expected for row in inserts)
    # Le texte Access va dans periode_access ; observation (note utilisateur) reste vide.
    assert all(row[7] is None for row in inserts)
    assert all(row[8]==(text if text is None else str(text)) for row in inserts)
    assert sum(counts.values())==3


def test_stage_date_pair_from_excel_date_cells():
    cur=Mock();cur.fetchone.return_value=(42,)
    cells='07/09/2026 - 17/09/2026'
    counts=import_stages_from_access(cur,lambda query: ([(42,'STAGE','LIEU',cells)],None),
        mois='2026-09',sme_periode_id=9,import_lot_id=None)
    inserts=[call.args[1] for call in cur.execute.call_args_list if 'INSERT INTO parcours_stage' in call.args[0]]
    assert all(row[3:5]==(date(2026,9,7),date(2026,9,17)) for row in inserts)
    assert sum(counts.values())==3


def test_stage_date_pair_excel_datetime_cells():
    cur=Mock();cur.fetchone.return_value=(42,)
    cells='07/09/2026 – 17/09/2026'
    counts=import_stages_from_access(cur,lambda query: ([(42,'STAGE','LIEU',cells)],None),
        mois='2026-09',sme_periode_id=9,import_lot_id=None)
    inserts=[call.args[1] for call in cur.execute.call_args_list if 'INSERT INTO parcours_stage' in call.args[0]]
    assert all(row[3:5]==(date(2026,9,7),date(2026,9,17)) for row in inserts)
    assert sum(counts.values())==3


@pytest.mark.parametrize('text,expected', [
    # Date impossible : rien n'est devin\u00e9, bornes du mois conserv\u00e9es.
    ('31/02/2026 \u2014 17/09/2026', (date(2026,9,1),date(2026,9,30))),
    # Fin avant le d\u00e9but (faute de frappe) : d\u00e9but conserv\u00e9, fin laiss\u00e9e vide.
    ('17/09/2026 \u2014 07/09/2026', (date(2026,9,17),None)),
])
def test_invalid_stage_dates_import_and_are_reported(text,expected):
    cur=Mock();cur.fetchone.return_value=(42,)
    warnings=[]
    import_stages_from_access(cur,lambda query: ([(42,'STAGE','LIEU',text)],None),
        mois='2026-09',sme_periode_id=9,import_lot_id=None,warnings=warnings)
    inserts=[call.args[1] for call in cur.execute.call_args_list if 'INSERT INTO parcours_stage' in call.args[0]]
    assert len(inserts)==3 and all(row[3:5]==expected for row in inserts)
    assert len(warnings)==1 and '3 p\u00e9riode(s) \u00e0 v\u00e9rifier' in warnings[0]


@pytest.mark.parametrize('text,expected', [
    ('DU 07/09/2026 AU 18/02/2027', (date(2026,9,7),date(2027,2,18))),
    ('01/07/2026 AU 07/10/2026', (date(2026,7,1),date(2026,10,7))),
    ('05/07/2026-05/02/2027', (date(2026,7,5),date(2027,2,5))),
    ('12 SEPTEMBRE AU 25 OCTOBRE 2026', (date(2026,9,12),date(2026,10,25))),
    ('06 SEPTEMBRE AU 29 OCTOBRE', (date(2026,9,6),date(2026,10,29))),
    ('2026-2027', (date(2026,9,1),date(2026,9,30))),
    ('', (date(2026,9,1),date(2026,9,30))),
    # Stage termin\u00e9 avant le mois import\u00e9 : on ne le fait pas dispara\u00eetre du mois.
    ('15/07/2025 au 15/02/2026', (date(2026,9,1),date(2026,9,30))),
])
def test_real_access_stage_formats(text,expected):
    from sme_gend.services.mysql_access_numerique_import import stage_dates_for_month
    assert stage_dates_for_month(text,date(2026,9,1),date(2026,9,30))[:2]==expected
