"""Fill the original DPF package, preserving styles, views, printing and native parts.

Only worksheet data/dependent counters change. All other ZIP members are copied
verbatim, avoiding the loss of template features in a workbook round trip.
"""
from collections import Counter
from copy import deepcopy
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from math import ceil
import posixpath
import re
from zipfile import ZipFile

from lxml import etree as ET
from openpyxl.formula.tokenizer import Tokenizer
from openpyxl.utils.cell import column_index_from_string, get_column_letter

from sme_gend.services.safe_paths import atomic_destination
from sme_gend.services.sme_dpf_row_format import row_to_dpf_liste_cells
from sme_gend.services.sme_dpf_scope import is_dpf_control_row, indisponible_bucket, filter_dpf_rows, dpf_numeric_row
from sme_gend.services.numerique_padmin import is_present_strict
from sme_gend.services.excel_style_helpers import build_grade_abbrev_map, grade_to_abbrev
from sme_gend.services.export_workbook_tables import detail_cells

NS = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
REL = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
Q = lambda name: '{' + NS + '}' + name
CELL = re.compile(r'(\$?[A-Z]{1,3})(\$?)(\d+)')


@dataclass
class Block:
    start: int
    end: int
    columns: tuple
    values: list
    people: list
    counter: int | None = None
    grade_column: str = 'B'
    counter_start: int = 9
    counter_end: int = 24
    donor: int | None = None


class TemplatePackage:
    def __init__(self, source):
        self.source = Path(source)
        with ZipFile(source) as archive:
            self.infos = archive.infolist()
            self.parts = {info.filename: archive.read(info) for info in self.infos}
        self.book = ET.fromstring(self.parts['xl/workbook.xml'])
        relationships = ET.fromstring(self.parts['xl/_rels/workbook.xml.rels'])
        targets = {r.get('Id'): posixpath.normpath(posixpath.join('xl', r.get('Target').lstrip('/')))
                   if not r.get('Target').startswith('/') else r.get('Target').lstrip('/') for r in relationships}
        self.paths = {s.get('name'): targets[s.get('{' + REL + '}id')] for s in self.book.find(Q('sheets'))}
        self.sheets = {name: ET.fromstring(self.parts[path]) for name, path in self.paths.items()}
        strings = ET.fromstring(self.parts['xl/sharedStrings.xml']) if 'xl/sharedStrings.xml' in self.parts else None
        self.strings = [''.join(item.itertext()) for item in strings] if strings is not None else []
        self.shifts = {}
        self.changed = set()
        self._rows = {}
        self._cells = {}
        styles = ET.fromstring(self.parts['xl/styles.xml'])
        self._fonts = [float(font.find(Q('sz')).get('val')) if font.find(Q('sz')) is not None else 11
                       for font in styles.find(Q('fonts'))]
        self._formats = list(styles.find(Q('cellXfs')))

    def value(self, cell):
        value = cell.find(Q('v'))
        if cell.get('t') == 's' and value is not None:
            return self.strings[int(value.text)]
        if cell.get('t') == 'inlineStr':
            return ''.join(cell.find(Q('is')).itertext())
        return value.text if value is not None else None

    def shift(self, sheet, row):
        return row + sum(amount for at, amount in self.shifts.get(sheet, []) if row >= at)

    def ref(self, text, sheet):
        return CELL.sub(lambda match: f'{match[1]}{match[2]}{self.shift(sheet, int(match[3]))}', text)

    def formula(self, text, sheet):
        try:
            tokens = Tokenizer('=' + text).items
        except Exception:
            return text
        for token in tokens:
            if token.type == 'OPERAND' and token.subtype == 'RANGE':
                value = token.value
                if '!' in value:
                    prefix, value = value.rsplit('!', 1)
                    target = prefix.strip("'").replace("''", "'")
                    token.value = prefix + '!' + self.ref(value, target)
                elif re.fullmatch(r'\$?[A-Z]{1,3}\$?\d+(?::\$?[A-Z]{1,3}\$?\d+)?', value):
                    token.value = self.ref(value, sheet)
        return ''.join(token.value for token in tokens)

    def prepare(self, plans):
        for name, blocks in plans.items():
            self.shifts[name] = [(block.end + 1, max(0, len(block.values) - (block.end - block.start + 1)))
                                 for block in blocks if len(block.values) > block.end - block.start + 1]
        for name, sheet in self.sheets.items():
            for node in sheet.iter():
                if node.tag == Q('row'):
                    node.set('r', str(self.shift(name, int(node.get('r')))))
                elif node.tag == Q('c'):
                    node.set('r', self.ref(node.get('r'), name))
                elif node.tag == Q('f') and node.text:
                    node.text = self.formula(node.text, name)
                for attr in ('ref', 'sqref', 'activeCell', 'topLeftCell'):
                    if node.get(attr):
                        node.set(attr, self.ref(node.get(attr), name))
                if node.tag == Q('brk') and node.get('id'):
                    node.set('id', str(self.shift(name, int(node.get('id')))))
            if self.shifts.get(name):
                self.changed.add(name)
        for defined in self.book.findall('.//' + Q('definedName')):
            if defined.text:
                defined.text = self.formula(defined.text, '')
        self._rows.clear()
        self._cells.clear()

    def cell(self, sheet, row, column):
        data = self.sheets[sheet].find(Q('sheetData'))
        if sheet not in self._rows:
            self._rows[sheet] = {int(item.get('r')): item for item in data}
        rows = self._rows[sheet]
        node = rows.get(row)
        if node is None:
            node = ET.Element(Q('row'), r=str(row))
            index = next((i for i, existing in enumerate(data) if int(existing.get('r')) > row), len(data))
            data.insert(index, node)
            rows[row] = node
        reference = f'{get_column_letter(column)}{row}'
        key = (sheet,row)
        if key not in self._cells:
            self._cells[key] = {cell.get('r'):cell for cell in node}
        cell = self._cells[key].get(reference)
        if cell is None:
            cell = ET.Element(Q('c'), r=reference)
            index = next((i for i, other in enumerate(node)
                          if column_index_from_string(re.sub(r'\d', '', other.get('r'))) > column), len(node))
            node.insert(index, cell)
            self._cells[key][reference] = cell
        return cell

    def set(self, sheet, row, column, value, *, formula=None):
        cell = self.cell(sheet, row, column)
        for node in list(cell):
            if node.tag in (Q('v'), Q('is'), Q('f')):
                cell.remove(node)
        cell.attrib.pop('t', None)
        if formula is not None:
            ET.SubElement(cell, Q('f')).text = formula.lstrip('=')
            ET.SubElement(cell, Q('v')).text = str(value)
        elif value is not None and value != '':
            if isinstance(value, (date, datetime)):
                value = value.strftime('%d/%m/%Y')
            if isinstance(value, (float, int)):
                ET.SubElement(cell, Q('v')).text = str(value)
            else:
                cell.set('t', 'inlineStr')
                text = ET.SubElement(ET.SubElement(cell, Q('is')), Q('t'))
                text.set('{http://www.w3.org/XML/1998/namespace}space', 'preserve')
                text.text = str(value)
        self.changed.add(sheet)

    def fill(self, name, block):
        start = self.shift(name, block.start)
        end = self.shift(name, block.end) + max(0, len(block.values) - (block.end - block.start + 1))
        data = self.sheets[name].find(Q('sheetData'))
        donor_index = self.shift(name, block.donor or block.start)
        donor = next((row for row in data if int(row.get('r')) == donor_index), None)
        donor = deepcopy(donor) if donor is not None else ET.Element(Q('row'), r=str(donor_index))
        merges = self.sheets[name].find(Q('mergeCells'))
        row_merges = []
        if merges is not None:
            for merge in list(merges):
                coords = list(CELL.finditer(merge.get('ref')))
                if len(coords) == 2 and int(coords[0][3]) == int(coords[1][3]) == donor_index:
                    row_merges.append((column_index_from_string(coords[0][1].replace('$','')),
                                       column_index_from_string(coords[1][1].replace('$',''))))
        existing = {int(row.get('r')) for row in data}
        for row_index in range(start, end + 1):
            if row_index not in existing:
                clone = deepcopy(donor)
                clone.set('r', str(row_index))
                for cell in clone:
                    cell.set('r', CELL.sub(lambda m: f'{m[1]}{row_index}', cell.get('r')))
                    for child in list(cell):
                        cell.remove(child)
                    cell.attrib.pop('t', None)
                index = next((i for i, row in enumerate(data) if int(row.get('r')) > row_index), len(data))
                data.insert(index, clone)
                if name in self._rows:
                    self._rows[name][row_index] = clone
                for left, right in row_merges:
                    if sum(left <= col <= right for col in block.columns) <= 1 and merges is not None:
                        ET.SubElement(merges, Q('mergeCell'), ref=f'{get_column_letter(left)}{row_index}:{get_column_letter(right)}{row_index}')
            for column in range(1, max(block.columns) + 1):
                self.set(name, row_index, column, None)
        # Empty template detail rows sometimes contain merges crossing two real
        # fields. Split only those detail merges; retain all heading merges.
        if merges is not None:
            for merge in list(merges):
                coords = list(CELL.finditer(merge.get('ref')))
                if len(coords) == 2 and int(coords[0][3]) == int(coords[1][3]) and start <= int(coords[0][3]) <= end:
                    left, right = [column_index_from_string(m[1].replace('$','')) for m in coords]
                    if sum(left <= col <= right for col in block.columns) > 1:
                        merges.remove(merge)
            merges.set('count', str(len(merges)))
        for offset, values in enumerate(block.values):
            target_row = self._rows[name][start + offset]
            if not target_row.get('ht') and donor.get('ht'):
                target_row.set('ht', donor.get('ht'))
                target_row.set('customHeight', donor.get('customHeight', '1'))
            for column, value in zip(block.columns, values):
                cell = self.cell(name, start + offset, column)
                if not cell.get('s'):
                    source = next((c for c in donor if c.get('r','').startswith(get_column_letter(column))
                                   and re.sub(r'\d', '', c.get('r')) == get_column_letter(column)), None)
                    if source is not None and source.get('s'):
                        cell.set('s', source.get('s'))
                self.set(name, start + offset, column, value)
            # Preserve the template's fonts/widths. Increase only data-row
            # heights when new wrapped content would overlap the next row.
            height = float(target_row.get('ht', '15'))
            for column,value in zip(block.columns,values):
                if value is None:
                    continue
                cell = self.cell(name,start+offset,column)
                fmt = self._formats[int(cell.get('s','0'))]
                alignment = fmt.find(Q('alignment'))
                if alignment is None or alignment.get('wrapText') not in ('1','true'):
                    continue
                size = self._fonts[int(fmt.get('fontId','0'))]
                width = 13.0
                for col in self.sheets[name].findall('.//' + Q('col')):
                    if int(col.get('min')) <= column <= int(col.get('max')):
                        width = float(col.get('width', '13'))
                        break
                capacity = max(1,width*11/max(size,1)-1)
                lines = sum(max(1,ceil(len(line)/capacity)) for line in str(value).split('\n'))
                height = max(height, lines*size*1.4+3)
            if height > float(target_row.get('ht','15')):
                target_row.set('ht',str(round(height,2)))
                target_row.set('customHeight','1')
        return start, start + len(block.values) - 1

    def save(self, destination):
        # Shifted and changed formula cells invalidate Excel's old calculation chain.
        self.parts.pop('xl/calcChain.xml', None)
        for path in ('[Content_Types].xml', 'xl/_rels/workbook.xml.rels'):
            root = ET.fromstring(self.parts[path])
            for item in list(root):
                if 'calcChain' in (item.get('PartName','') + item.get('Type','')):
                    root.remove(item)
            self.parts[path] = ET.tostring(root, xml_declaration=True, encoding='UTF-8', standalone=True)
        calc = self.book.find(Q('calcPr'))
        if calc is None:
            calc = ET.SubElement(self.book, Q('calcPr'))
        calc.set('fullCalcOnLoad', '1'); calc.set('forceFullCalc', '1'); calc.set('calcMode', 'auto')
        self.parts['xl/workbook.xml'] = ET.tostring(self.book, xml_declaration=True, encoding='UTF-8', standalone=True)
        for name in self.changed:
            sheet = self.sheets[name]
            data = sheet.find(Q('sheetData'))
            dimension = sheet.find(Q('dimension'))
            if dimension is not None and len(data):
                old = dimension.get('ref').split(':')[-1]
                last_column = re.sub(r'\d', '', old)
                dimension.set('ref', f'A1:{last_column}{max(int(row.get("r")) for row in data)}')
        # Retain string IDs used by headings, but discard unreferenced old agent
        # strings so hidden archival copies cannot leak the previous personnel.
        if 'xl/sharedStrings.xml' in self.parts:
            used = set()
            references = []
            for sheet in self.sheets.values():
                for cell in sheet.findall('.//' + Q('c')):
                    if cell.get('t') == 's' and cell.find(Q('v')) is not None:
                        used.add(int(cell.find(Q('v')).text))
                        references.append(cell)
            root = ET.fromstring(self.parts['xl/sharedStrings.xml'])
            mapping = {old: new for new, old in enumerate(sorted(used))}
            for index, item in reversed(list(enumerate(root))):
                if index not in used:
                    root.remove(item)
            for cell in references:
                cell.find(Q('v')).text = str(mapping[int(cell.find(Q('v')).text)])
            root.set('count', str(len(references)))
            root.set('uniqueCount', str(len(used)))
            self.parts['xl/sharedStrings.xml'] = ET.tostring(root, xml_declaration=True, encoding='UTF-8', standalone=True)
            self.changed.update(name for name,sheet in self.sheets.items()
                                if any(cell.get('t') == 's' for cell in sheet.findall('.//' + Q('c'))))
        for name in self.changed:
            self.parts[self.paths[name]] = ET.tostring(self.sheets[name], xml_declaration=True, encoding='UTF-8', standalone=True)
        destination = Path(destination).resolve()
        if destination == self.source.resolve():
            raise ValueError('Le fichier modèle ne peut pas être écrasé.')
        destination.parent.mkdir(parents=True, exist_ok=True)
        with atomic_destination(destination, temporary_suffix='.xlsx') as temporary:
            with ZipFile(temporary, 'w') as archive:
                for info in self.infos:
                    if info.filename in self.parts:
                        archive.writestr(info, self.parts[info.filename])
        return destination


def build_template_dpf(template, destination, data, grades, details, movements=()):
    """Preserve the official workbook and fill the existing personnel tables."""
    from sme_gend.services.sme_dpf_excel_export import _month_label_fr
    package = TemplatePackage(template)
    required = {'LISTE GNLE', 'III- LISTE DE PRESENTS', 'IV- INDISPONIBLES',
                'V- CONTROLE SPECIAL DPF', 'VI-STAGIAIRES', 'I- SITUATION NUMERIQUE DES EFF',
                'VII- ETAT DE VARIATION DES EFF.'}
    if not required <= package.sheets.keys():
        raise ValueError('Le modèle SME DPF ne contient pas toutes les feuilles attendues.')
    for name,header_row in [('LISTE GNLE',2),('III- LISTE DE PRESENTS',4),
                             ('V- CONTROLE SPECIAL DPF',2),('VI-STAGIAIRES',3)]:
        label = package.value(package.cell(name,header_row,1))
        if not isinstance(label,str) or not label.strip().upper().startswith('N'):
            raise ValueError(f'Zones de données du modèle DPF non reconnues : {name}. Le modèle original doit être utilisé.')
    rows = filter_dpf_rows(data.liste_gnle)
    gmap = build_grade_abbrev_map(grades)
    general = lambda people: [row_to_dpf_liste_cells(row, index, grades) for index, row in enumerate(people, 1)]
    def detail(people, kind='stage'):
        result = []
        for index, row in enumerate(people, 1):
            nature, lieu, reference, debut, fin, obs = detail_cells(row, details)
            base = [index, grade_to_abbrev(row.grade, gmap), row.noms or '', row.structure or '']
            period = ' - '.join(str(value.strftime('%d/%m/%Y') if isinstance(value,(date,datetime)) else value)
                                for value in (debut, fin) if value)
            result.append(base + ([period] if kind=='short' else [obs] if kind=='obs'
                                  else [lieu,None,None,None] if kind=='detention'
                                  else [nature, lieu, reference, debut] if kind=='mission'
                                  else [nature, lieu, period, obs]))
        return result
    core = [row for row in rows if not is_dpf_control_row(row)]
    controls = [row for row in rows if is_dpf_control_row(row)]
    bucket = lambda people, key: [row for row in people if not is_present_strict(row) and indisponible_bucket(row) == key]
    def full(start,end,people,counter=None,donor=None):
        return Block(start,end,tuple(range(1,17)),general(people),people,counter,'D',17,31,donor)
    def brief(start,end,people,kind='stage',counter=None,columns=None,donor=None):
        return Block(start,end,columns or tuple(range(1,9)),detail(people,kind),people,counter,'B',9,23,donor)
    plans = {
        'LISTE GNLE': [full(3,496,rows)],
        'III- LISTE DE PRESENTS': [full(5,36,[r for r in core if is_present_strict(r)],4)],
        'V- CONTROLE SPECIAL DPF': [full(4,28,[r for r in controls if is_present_strict(r)],3),
            full(30,51,bucket(controls,'malades'),29),full(53,62,bucket(controls,'stages_locaux'),52),
            full(64,113,bucket(controls,'stages_etranger'),63),full(115,565,bucket(controls,'deserteurs'),114)],
        'IV- INDISPONIBLES': [brief(6,6,bucket(core,'malades'),'short',columns=(1,2,3,5,7)),
            brief(10,12,bucket(core,'stages_internes'),counter=10),
            brief(16,19,bucket(core,'stages_etranger')),
            brief(23,30,bucket(core,'stages_locaux'),counter=23),
            brief(35,39,[r for r in bucket(core,'conges') if 'exp' not in (r.position_admin or '').casefold()], 'short',columns=(1,2,3,5,7)),
            brief(43,48,[r for r in core if 'matern' in (r.position_admin or '').casefold()]),
            brief(52,56,[r for r in bucket(core,'conges') if 'exp' in (r.position_admin or '').casefold()], 'obs',columns=(1,2,3,5,8)),
            brief(60,63,[r for r in core if any(word in (r.position_admin or '').casefold() for word in ('prison','detention','punis'))], 'detention'),
            brief(66,486,bucket(core,'missions'),'mission',67)],
        'VI-STAGIAIRES': [brief(4,16,bucket(rows,'stages_locaux'),counter=3),
            brief(20,30,bucket(rows,'stages_internes'),counter=20),brief(34,83,bucket(rows,'stages_etranger'),counter=32)],
    }
    if 'I- LISTE GNLE (2)' in package.sheets:
        plans['I- LISTE GNLE (2)'] = [full(2,434,rows)]
    for block in plans['VI-STAGIAIRES']:
        block.counter_end = 24
    # Old hidden scratch lists are not current-month sources. Preserve their
    # sheets and formatting while clearing the inherited personal records.
    for name,start,end,width in [('Feuil1',7,33,18),('Feuil3',3,119,16),('UPC_9',4,95,8),
                                 ('Feuil2',4,94,8),('UPC9',4,94,7),('DETACHES',4,404,7)]:
        if name in package.sheets:
            plans[name] = [Block(start,end,tuple(range(1,width+1)),[],[])]
    def movement_values(items):
        structures = {(row.noms or '').casefold(): row.structure for row in rows}
        return [[i,grade_to_abbrev(item.grade,gmap),item.nom,item.structure_code or structures.get((item.nom or '').casefold()),
                 getattr(item,'reference_dossier',None),item.observ_display] for i,item in enumerate(items,1)]
    gains, losses = [m for m in movements if m.is_gain], [m for m in movements if m.is_perte]
    plans['VII- ETAT DE VARIATION DES EFF.'] = [Block(6,8,(1,2,3,4,6,8),movement_values(gains),[]),
                                             Block(12,14,(1,2,3,4,6,8),movement_values(losses),[])]
    package.prepare(plans)
    for name, blocks in plans.items():
        for block in blocks:
            first,last = package.fill(name,block)
            if block.counter is None:
                continue
            row = package.shift(name,block.counter)
            counts = Counter(grade_to_abbrev(person.grade,gmap) for person in block.people)
            represented = set()
            for col in range(block.counter_start,block.counter_end+1):
                # The original grade headings may be on the counter row or the
                # preceding row. Use their actual labels, never an offset guess.
                label = None
                for header_row in (row-1,row):
                    value = package.value(package.cell(name,header_row,col))
                    if value in {'GDB','CLM','COL','LCL','CDT','CNE','LTN','SLT','ASP','ADM','ADC','ADJ','MDC','MDL','ESO','SGT','SDT'}:
                        label = value; break
                if label is None:
                    label = (['GDB','CLM','COL','LCL','CDT','CNE','LTN','SLT','ASP','ADM','ADC','ADJ','MDC','MDL','SDT']
                             if block.counter_start==17 else
                             ['GDB','CLM','COL','LCL','CDT','CNE','LTN','SLT','ASP','ADM','ADC','ADJ','MDC','MDL','SDT'])[col-block.counter_start]
                formula = f'COUNTIF({block.grade_column}{first}:{block.grade_column}{max(first,last)},"{label}")'
                represented.add(label)
                package.set(name,row,col,counts[label],formula=formula)
            extra = sum(count for code,count in counts.items() if code not in represented)
            package.set(name,row,block.counter_end+1,len(block.people),
                        formula=f'SUM({get_column_letter(block.counter_start)}{row}:{get_column_letter(block.counter_end)}{row})+{extra}')
    control_name = 'V- CONTROLE SPECIAL DPF'
    for cell in package.sheets[control_name].findall('.//' + Q('c')):
        formula = cell.find(Q('f'))
        if formula is not None and '#REF!' in (formula.text or ''):
            refs = [f'AF{package.shift(control_name,block.counter)}' for block in plans[control_name]]
            match = CELL.fullmatch(cell.get('r'))
            package.set(control_name,int(match[3]),column_index_from_string(match[1]),
                        sum(len(block.people) for block in plans[control_name]),formula='SUM('+','.join(refs)+')')
    summary = 'I- SITUATION NUMERIQUE DES EFF'
    package.set(summary,2,1,'Mois de : '+_month_label_fr(data.mois))
    summary_groups = {}
    for row in rows:
        summary_groups.setdefault(dpf_numeric_row(row),[]).append(row)
    codes = {3:'CLM',4:'COL',5:'LCL',6:'CDT',7:'CNE',8:'LTN',9:'SLT',10:'ASP',12:'ADM',13:'ADC',14:'ADJ',15:'MDC',16:'MDL',18:'SDT'}
    from sme_gend.services.sme_dpf_grade_columns import add_grade_columns
    present_grades = {grade_to_abbrev(row.grade,gmap) for row in rows}
    missing_officers = [code for code in ('GA','GCA','GDI','GDB') if code in present_grades]
    missing_ncos = [code for code in ('SGC','SCH','SGT','ESO') if code in present_grades]
    mapped, added = add_grade_columns(package,summary,missing_officers,missing_ncos)
    codes = {**{mapped(col):code for col,code in codes.items()},**added}
    officer_start, officer_total = 3,mapped(11)
    nco_start,nco_total = mapped(12),mapped(17)
    soldier,soldier_total,grand_total = mapped(18),mapped(19),mapped(20)
    totals = Counter()
    for row_index in range(5,17):
        subset = summary_groups.get(row_index,[])
        counts = Counter(grade_to_abbrev(row.grade,gmap) for row in subset)
        for col,code in codes.items():
            package.set(summary,row_index,col,counts[code]);totals[col]+=counts[code]
        unknown = set(counts) - set(codes.values())
        if unknown:
            raise ValueError('Grades non classables dans le modèle DPF : '+', '.join(sorted(unknown)))
        for col,formula,value in [
            (officer_total,f'SUM({get_column_letter(officer_start)}{row_index}:{get_column_letter(officer_total-1)}{row_index})',sum(counts[codes[c]] for c in range(officer_start,officer_total))),
            (nco_total,f'SUM({get_column_letter(nco_start)}{row_index}:{get_column_letter(nco_total-1)}{row_index})',sum(counts[codes[c]] for c in range(nco_start,nco_total))),
            (soldier_total,f'SUM({get_column_letter(soldier)}{row_index})',counts['SDT']),
            (grand_total,f'{get_column_letter(officer_total)}{row_index}+{get_column_letter(nco_total)}{row_index}+{get_column_letter(soldier_total)}{row_index}',len(subset))]:
            package.set(summary,row_index,col,value,formula=formula);totals[col]+=value
    for col in range(3,grand_total+1):
        if col in codes or col in (officer_total,nco_total,soldier_total,grand_total):
            package.set(summary,17,col,totals[col],formula=f'SUM({get_column_letter(col)}5:{get_column_letter(col)}16)')
    return package.save(destination)
