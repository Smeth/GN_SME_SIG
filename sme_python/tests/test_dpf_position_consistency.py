from types import SimpleNamespace

import pytest

from test_sme_dpf_scope import _row
from sme_gend.services.sme_dpf_scope import (
    dpf_numeric_row, indisponible_bucket, is_dpf_stagiaire, is_dpf_controle_malade,
)
from sme_gend.services.export_workbook_tables import detail_cells


@pytest.mark.parametrize('label,expected', [
    ('Punis',11),('Prison MA',11),('Inst Mise Route',10),('Déserteur',9),
    ('Congé maladie',12),('Malade',12),('En mission',14),('Mission',14),
    ('Stage local',16),('StageLocal',16),('Stage extérieur',16),('StageEx',16),
    ('Stage interne',16),('StageInterne',16),('CongéAdmin',13),
])
def test_numeric_positions_have_the_same_business_classification(monkeypatch,label,expected):
    monkeypatch.setattr('sme_gend.services.sme_dpf_scope.is_dpf_present',lambda _:False)
    assert dpf_numeric_row(_row(position_admin=label))==expected


@pytest.mark.parametrize('label,bucket', [('Stage local','stages_locaux'),
    ('Stage extérieur','stages_etranger'),('Stage interne','stages_internes'),
    ('En mission','missions'),('Congé maladie','malades')])
def test_dpf_buckets_accept_the_catalogue_aliases(label,bucket):
    assert indisponible_bucket(_row(position_admin=label))==bucket
    if label.startswith('Stage'):
        assert is_dpf_stagiaire(_row(position_admin=label))
    if label=='Congé maladie':
        assert is_dpf_controle_malade(_row(structure='CS-DPF',position_admin=label))


@pytest.mark.parametrize('label,kind', [('En mission','mission'),('Congé maladie','malade'),
    ('Stage local','stage'),('Stage extérieur','stage'),('Stage interne','stage')])
def test_alias_keeps_the_real_satellite_details(label,kind):
    row=_row(id='1',position_admin=label)
    keys={key:{} for key in ('missions','malades','stages_loc','stages_ex','stages_internal',
                            'conges','positions','deserteurs')}
    if kind=='mission':
        keys['missions']['1']=SimpleNamespace(nature='Mission réelle',lieu_mission='Lieu',refnds='NDS',date_depart='2026-09-01')
        assert detail_cells(row,keys)[:3]==['Mission réelle','Lieu','NDS']
    elif kind=='malade':
        keys['malades']['1']=SimpleNamespace(pathologie='Détail registre',date_constat='2026-09-01',obs='Observation')
        assert detail_cells(row,keys)[0]=='Détail registre'
    else:
        key={'Stage local':'stages_loc','Stage extérieur':'stages_ex','Stage interne':'stages_internal'}[label]
        keys[key]['1']=SimpleNamespace(nature_stage='Formation',lieu_stage='Centre',reference_dossier='REF',date_debut_fin='Période')
        assert detail_cells(row,keys)[:3]==['Formation','Centre','REF']


def test_sick_leave_never_uses_an_unrelated_administrative_leave_record():
    row=_row(id='1',position_admin='Congé maladie')
    details={'malades':{},'conges':{'1':SimpleNamespace(type_label='CONGE ADMIN INAPPROPRIE')},
             'positions':{}}
    assert detail_cells(row,details)[0]=='Congé maladie'
