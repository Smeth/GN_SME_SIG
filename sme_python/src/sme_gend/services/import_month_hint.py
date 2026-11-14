"""Non-authoritative month suggestion from a source file's full path."""
from pathlib import PurePath
import re
import unicodedata


def suggest_import_month(path: str | PurePath) -> str | None:
    text = ''.join(c for c in unicodedata.normalize('NFKD', str(path).casefold())
                   if not unicodedata.combining(c))
    months = set(re.findall(r'(?<!\d)((?:20\d{2})[-_](?:0[1-9]|1[0-2]))(?!\d)', text))
    months = {month.replace('_', '-') for month in months}
    years = set(re.findall(r'(?<!\d)(20\d{2})(?!\d)', text))
    names = ('janvier', 'fevrier', 'mars', 'avril', 'mai', 'juin', 'juillet',
             'aout', 'septembre', 'octobre', 'novembre', 'decembre')
    named = {index for index, name in enumerate(names, 1)
             if re.search(r'(?<![a-z])' + name + r'(?![a-z])', text)}
    if len(years) == 1 and len(named) == 1:
        months.add(f'{next(iter(years))}-{next(iter(named)):02d}')
    return next(iter(months)) if len(months) == 1 else None
