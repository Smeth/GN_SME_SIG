"""Lecture des périodes de stage saisies en texte libre dans Access (``DateDebutFin``).

Formats rencontrés dans les archives :
  « 15/07/2025 au 15/02/2026 », « DU 07/09/2026 AU 18/02/2027 », « 05/07/2025-05/02/2026 »,
  « 12 SEPTEMBRE AU 25 OCTOBRE 2026 », « 06 SEPTEMBRE AU 29 OCTOBRE » (année implicite),
  mais aussi « 2026-2027 » (années seules), « 09/07/2027 » (une seule date) ou vide.

Règle : on ne devine jamais une date absente. Seules deux dates lisibles donnent une
période ; une fin antérieure au début (faute de frappe) garde le début et laisse la
fin vide, à corriger par l'utilisateur.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime

OK = "ok"
INVERTED = "fin avant début"
EMPTY = "vide"
SINGLE = "une seule date"
YEARS_ONLY = "années seulement"
UNREADABLE = "illisible"

_MONTHS = {
    "JANVIER": 1, "FEVRIER": 2, "MARS": 3, "AVRIL": 4, "MAI": 5, "JUIN": 6, "JUILLET": 7,
    "AOUT": 8, "SEPTEMBRE": 9, "OCTOBRE": 10, "NOVEMBRE": 11, "DECEMBRE": 12,
}
_TOKEN = re.compile(
    r"(?P<iso>\b(?P<iy>\d{4})-(?P<im>\d{1,2})-(?P<id>\d{1,2})\b)"
    r"|(?P<num>\b(?P<d>\d{1,2})[/.-](?P<m>\d{1,2})[/.-](?P<y>\d{2,4})\b)"
    r"|(?P<txt>\b(?P<td>\d{1,2})(?:ER)?\s+(?P<tm>" + "|".join(_MONTHS) + r")\b(?:\s+(?P<ty>\d{4})\b)?)"
)
_YEARS = re.compile(r"^\s*(19|20)\d{2}\s*[-–—/]\s*(19|20)\d{2}\s*$")


@dataclass(frozen=True)
class StagePeriod:
    start: date | None
    end: date | None
    status: str
    note: str = ""


def _plain(text: str) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return " ".join(text.upper().split())


def _make(year: int, month: int, day: int) -> date | None:
    if year < 100:
        year += 2000
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _fmt_day(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        value = value.date()
    if isinstance(value, date):
        return value.strftime("%d/%m/%Y")
    text = str(value).strip()
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2}).*", text)
    return f"{m[3]}/{m[2]}/{m[1]}" if m else text


def _as_date(value: object) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2}).*", str(value or "").strip())
    return _make(int(m[1]), int(m[2]), int(m[3])) if m else None


def _is_month_bounds(start: date | None, end: date | None) -> bool:
    """Dates = 1er et dernier jour d'un même mois : bornes de repli de l'import."""
    if start is None or end is None or start.day != 1 or (start.year, start.month) != (end.year, end.month):
        return False
    following = date(end.year + (end.month == 12), end.month % 12 + 1, 1)
    return (following - end).days == 1


def stage_display_period(date_debut: object, date_fin: object, periode_access: object = None) -> str | None:
    """Période affichée pour un stage (écran, exports).

    Le texte d'origine d'Access (``periode_access``) est montré quand les dates
    stockées n'en ont pas été déduites : aucune date, bornes de repli du mois (1er →
    dernier jour), ou fin absente parce que le texte était incohérent. Ces bornes ne
    doivent pas passer pour de vraies dates. Sinon : « jj/mm/aaaa — jj/mm/aaaa ».
    Des dates corrigées dans l'application (autres que les bornes) l'emportent.
    """
    raw = str(periode_access or "").strip()
    start, end = _as_date(date_debut), _as_date(date_fin)
    if raw and (
        (start is None and end is None)
        or _is_month_bounds(start, end)
        or (end is None and parse_stage_period(raw).status != OK)
    ):
        return raw
    d0, d1 = _fmt_day(date_debut), _fmt_day(date_fin)
    if d0 and d1:
        return f"{d0} — {d1}"
    return d0 or d1 or raw or None


def parse_stage_period(value: object, *, reference: date | None = None) -> StagePeriod:
    """Période d'un texte Access. ``reference`` fournit l'année des dates sans année."""
    if isinstance(value, datetime):
        return StagePeriod(value.date(), None, SINGLE, "Date unique (début ou fin ?)")
    if isinstance(value, date):
        return StagePeriod(value, None, SINGLE, "Date unique (début ou fin ?)")
    raw = str(value or "").strip()
    if not raw:
        return StagePeriod(None, None, EMPTY)
    if _YEARS.match(raw):
        return StagePeriod(None, None, YEARS_ONLY, "Seules les années sont indiquées.")
    text = _plain(raw)
    tokens = []
    for match in _TOKEN.finditer(text):
        if match["iso"]:
            tokens.append((int(match["iy"]), int(match["im"]), int(match["id"])))
        elif match["num"]:
            tokens.append((int(match["y"]), int(match["m"]), int(match["d"])))
        else:
            tokens.append((int(match["ty"]) if match["ty"] else None, _MONTHS[match["tm"]], int(match["td"])))
    if len(tokens) == 1:
        y, m, d = tokens[0]
        single = _make(y, m, d) if y else None
        return StagePeriod(single, None, SINGLE, "Une seule date : début ou fin ?")
    if len(tokens) != 2:
        return StagePeriod(None, None, UNREADABLE, "Format non reconnu.")
    (y0, m0, d0), (y1, m1, d1) = tokens
    if y1 is None:
        y1 = y0 if y0 is not None else (reference.year if reference else None)
    if y0 is None and y1 is not None:
        y0 = y1 if (m0, d0) <= (m1, d1) else y1 - 1
    if y0 is None or y1 is None:
        return StagePeriod(None, None, UNREADABLE, "Année manquante.")
    start, end = _make(y0, m0, d0), _make(y1, m1, d1)
    if start is None or end is None:
        return StagePeriod(None, None, UNREADABLE, "Date impossible (jour ou mois invalide).")
    if end < start:
        return StagePeriod(start, None, INVERTED,
                           f"Fin {end:%d/%m/%Y} antérieure au début : fin laissée vide.")
    return StagePeriod(start, end, OK)
