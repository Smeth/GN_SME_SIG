"""Extend the model's numeric matrix using its existing column/cell styles."""
from copy import deepcopy
import re

from lxml import etree as ET
from openpyxl.formula.tokenizer import Tokenizer
from openpyxl.utils.cell import column_index_from_string, get_column_letter


def add_grade_columns(package, name, missing_officers, missing_ncos):
    from sme_gend.services.sme_dpf_template import Q, CELL
    insertions = [(3, code, 3) for code in missing_officers] + [
        (16 if code in {'SGC','SCH'} else 17, code, 16) for code in missing_ncos]
    def mapped(column):
        return column + sum(at <= column for at, _, _ in insertions)
    if not insertions:
        return mapped, {}
    def reference(value, expand=False):
        parts = value.split(':')
        def cell(text, first=False):
            match = re.fullmatch(r'(\$?)([A-Z]{1,3})(\$?\d+)?', text)
            if not match:
                return text
            old = column_index_from_string(match[2])
            new = mapped(old)
            if first and expand:
                new -= sum(at == old for at, _, _ in insertions)
            return match[1] + get_column_letter(new) + (match[3] or '')
        return ':'.join(cell(part, index == 0) for index, part in enumerate(parts))
    def formula(text, current):
        try:
            tokens = Tokenizer('='+text).items
        except Exception:
            return text
        for token in tokens:
            if token.type != 'OPERAND' or token.subtype != 'RANGE':
                continue
            value = token.value
            if '!' in value:
                prefix, address = value.rsplit('!', 1)
                if prefix.strip("'").replace("''", "'") == name:
                    token.value = prefix+'!'+reference(address)
            elif current == name:
                token.value = reference(value)
        return ''.join(token.value for token in tokens)
    sheet = package.sheets[name]
    merges = sheet.find(Q('mergeCells'))
    anchor_moves = []
    if merges is not None:
        for merge in merges:
            old = merge.get('ref')
            new = reference(old, expand=True)
            merge.set('ref', new)
            old_anchor = reference(old.split(':')[0])
            new_anchor = new.split(':')[0]
            if old_anchor != new_anchor:
                anchor_moves.append((old_anchor, new_anchor))
    columns = sheet.find(Q('cols'))
    originals = list(columns) if columns is not None else []
    if columns is not None:
        for column in list(columns):
            columns.remove(column)
        for column in originals:
            for old in range(int(column.get('min')), int(column.get('max'))+1):
                clone = deepcopy(column)
                clone.set('min', str(mapped(old))); clone.set('max', str(mapped(old)))
                columns.append(clone)
    for current, root in package.sheets.items():
        for node in root.iter():
            if node.tag == Q('f') and node.text:
                changed = formula(node.text, current)
                if changed != node.text:
                    node.text = changed
                    package.changed.add(current)
            if current == name:
                if node.tag == Q('c'):
                    node.set('r', reference(node.get('r')))
                for attr in ('ref', 'sqref', 'activeCell', 'topLeftCell'):
                    if node.tag != Q('mergeCell') and node.get(attr):
                        node.set(attr, ' '.join(reference(part) for part in node.get(attr).split()))
    for defined in package.book.findall('.//' + Q('definedName')):
        if defined.text:
            defined.text = formula(defined.text, '')
    for old, new in anchor_moves:
        cell = next((cell for cell in sheet.findall('.//' + Q('c')) if cell.get('r') == old), None)
        if cell is not None:
            cell.set('r', new)
    package._rows.clear(); package._cells.clear()
    added = {}
    for index, (at, code, donor) in enumerate(insertions):
        new = at + sum(previous_at <= at for previous_at, _, _ in insertions[:index])
        added[new] = code
        if columns is not None:
            original = next((col for col in originals if int(col.get('min')) <= donor <= int(col.get('max'))), None)
            if original is not None:
                clone = deepcopy(original); clone.set('min', str(new)); clone.set('max', str(new)); columns.append(clone)
        for row in range(4, 18):
            source = package.cell(name,row,mapped(donor))
            target = package.cell(name,row,new)
            if source.get('s'):
                target.set('s',source.get('s'))
        package.set(name,4,new,code)
    if columns is not None:
        columns[:] = sorted(columns, key=lambda col:int(col.get('min')))
    for row in sheet.find(Q('sheetData')):
        row[:] = sorted(row, key=lambda cell:column_index_from_string(CELL.fullmatch(cell.get('r'))[1].replace('$','')))
        if row.get('spans'):
            left,right=map(int,row.get('spans').split(':'))
            row.set('spans',f'{mapped(left)}:{mapped(right)}')
    package.changed.add(name)
    return mapped, added
