from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

import pytest
from openpyxl import load_workbook

from test_sme_dpf_scope import _row
from sme_gend.services.sme_dpf_service import SmeDpfBundle
from sme_gend.services.sme_dpf_template import build_template_dpf


TEMPLATE = Path(__file__).resolve().parents[1] / 'SME_DPF_MAI_2026.xlsx'
DETAILS = {key:{} for key in ('missions','malades','deserteurs','stages_loc','stages_ex',
                              'stages_internal','conges','conges_by_type','positions')}


@pytest.fixture
def faithful(tmp_path,monkeypatch):
    monkeypatch.setattr('sme_gend.services.sme_dpf_template.is_present_strict', lambda r: r.position_admin == 'Présent')
    rows = [_row(id=str(i),noms=f'NEW AGENT {i}',grade='MDC',structure='DPF',position_admin='Présent') for i in range(40)]
    rows += [_row(id=str(i),noms=f'NEW AGENT {i}',grade='ADJ',structure='CS-DPF',position_admin='StageInterne') for i in range(40,80)]
    rows += [_row(id='80',noms='=LITERAL AGENT',grade='GDB',structure='CS-DPF',position_admin='Présent')]
    target = tmp_path/'DPF.xlsx'
    build_template_dpf(TEMPLATE,target,SmeDpfBundle('2026-09',liste_gnle=rows),[],DETAILS)
    return target,rows


def test_all_native_template_styles_and_printing_survive(faithful):
    target,rows=faithful
    before,after=load_workbook(TEMPLATE),load_workbook(target)
    assert before.sheetnames == after.sheetnames
    for name in before.sheetnames:
        a,b=before[name],after[name]
        assert a.sheet_state == b.sheet_state
        assert str(a.page_setup) == str(b.page_setup)
        assert str(a.page_margins) == str(b.page_margins)
        if name != 'I- SITUATION NUMERIQUE DES EFF':
            assert {key:str(value) for key,value in a.column_dimensions.items()} == {key:str(value) for key,value in b.column_dimensions.items()}
    with ZipFile(TEMPLATE) as a,ZipFile(target) as b:
        for name in a.namelist():
            if not (name.startswith('xl/worksheets/') or name in (
                'xl/workbook.xml','xl/_rels/workbook.xml.rels','xl/sharedStrings.xml',
                'xl/calcChain.xml','[Content_Types].xml')):
                assert a.read(name)==b.read(name),name
    assert after['III- LISTE DE PRESENTS']['A1'].value==before['III- LISTE DE PRESENTS']['A1'].value
    assert after['III- LISTE DE PRESENTS']['A1'].style_id==before['III- LISTE DE PRESENTS']['A1'].style_id
    assert 'A2:P3' in after['III- LISTE DE PRESENTS'].merged_cells
    before.close();after.close()


def test_agents_overflow_without_overwriting_headers_or_hiding_old_agents(faithful):
    target,rows=faithful
    wb=load_workbook(target)
    assert [wb['LISTE GNLE'].cell(i+3,2).value for i in range(len(rows))] == [row.noms for row in rows]
    assert wb['LISTE GNLE'].cell(len(rows)+2,2).data_type == 's'
    # 40 internal trainees extend the 11-row original block by 29 rows.
    assert wb['VI-STAGIAIRES']['A60'].value == "10- STAGIAIRES A L'ETRANGER"
    assert sum(wb['VI-STAGIAIRES'].cell(r,3).value is not None for r in range(20,60)) == 40
    assert not any('#REF!' in str(c.value) for sheet in wb for c in sheet._cells.values())
    # Hidden scratch sheets retain layout, but not old personal records.
    for name in ('Feuil1','Feuil3','UPC_9','Feuil2','UPC9','DETACHES'):
        assert wb[name].sheet_state == 'hidden'
        assert not any(isinstance(wb[name].cell(r,1).value,(int,float)) for r in range(4,wb[name].max_row+1))
    wb.close()


def test_cached_totals_include_grades_without_a_dedicated_template_column(faithful):
    target,rows=faithful
    wb=load_workbook(target,data_only=True)
    summary=wb['I- SITUATION NUMERIQUE DES EFF']
    assert summary.cell(17,summary.max_column).value==len(rows)
    assert summary['L17'].value==1
    assert summary['R17'].value==80
    assert summary['C7'].value==1
    wb.close()


def test_missing_grades_have_their_own_columns_in_the_right_categories(tmp_path,monkeypatch):
    monkeypatch.setattr('sme_gend.services.sme_dpf_template.is_present_strict', lambda r: True)
    rows=[_row(noms='General',grade='GDB',structure='DPF',position_admin='Présent'),
          _row(noms='Sergeant',grade='SCH',structure='DPF',position_admin='Présent'),
          _row(noms='Other',grade='MDC',structure='DPF',position_admin='Présent')]
    target=tmp_path/'grades.xlsx'
    build_template_dpf(TEMPLATE,target,SmeDpfBundle('2026-09',liste_gnle=rows),[],DETAILS)
    wb=load_workbook(target);cached=load_workbook(target,data_only=True);source=load_workbook(TEMPLATE)
    sheet=wb['I- SITUATION NUMERIQUE DES EFF'];values=cached[sheet.title];original=source[sheet.title]
    assert sheet['C4'].value=='GDB' and sheet['Q4'].value=='SCH'
    assert values['C17'].value==values['Q17'].value==1
    assert values['L17'].value==1 and values['S17'].value==2 and values['V17'].value==3
    assert sheet['C4'].style_id==original['C4'].style_id
    assert sheet['Q4'].style_id==original['P4'].style_id
    assert 'C3:L3' in sheet.merged_cells and 'M3:S3' in sheet.merged_cells
    assert sheet['C3'].value=='Officiers' and sheet['M3'].value=='Sous-officiers'
    assert sheet['L5'].value=='=SUM(C5:K5)' and sheet['S5'].value=='=SUM(M5:R5)'
    wb.close();cached.close();source.close()


def test_refuse_overwriting_template_before_disk_changes(monkeypatch):
    original=sha256(TEMPLATE.read_bytes()).hexdigest()
    with pytest.raises(ValueError,match='écrasé'):
        build_template_dpf(TEMPLATE,TEMPLATE,SmeDpfBundle('2026-09'),[],DETAILS)
    assert sha256(TEMPLATE.read_bytes()).hexdigest()==original


def test_packaged_template_is_resolved_from_modeles(tmp_path,monkeypatch):
    from sme_gend.services import sme_dpf_excel_export as module
    models=tmp_path/'modeles';models.mkdir()
    target=models/'SME_DPF_MAI_2026.xlsx';target.write_bytes(b'template')
    monkeypatch.setattr(module,'project_root',lambda:tmp_path)
    assert module.resolve_sme_dpf_template(SimpleNamespace())==target


def test_punished_agent_is_counted_in_prison_not_general_absence(tmp_path):
    target=tmp_path/'prison.xlsx'
    rows=[_row(id='1',noms='Agent test',grade='MDC',structure='DPF',position_admin='Punis')]
    build_template_dpf(TEMPLATE,target,SmeDpfBundle('2026-09',liste_gnle=rows),[],DETAILS)
    wb=load_workbook(target,data_only=True)
    summary=wb['I- SITUATION NUMERIQUE DES EFF']
    assert summary['T11'].value==1 and summary['T6'].value==0 and summary['T17'].value==1
    wb.close()
