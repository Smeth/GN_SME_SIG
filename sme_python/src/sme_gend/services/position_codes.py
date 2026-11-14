"""Stable business codes, including labels supplied by the original catalogue."""
import unicodedata

LABELS = {
    'present': ('Présent', 'Présent au corps'),
    'stage_interne': ('StageInterne', 'Stage interne'),
    'detache': ('Détaché',), 'deserteur': ('Déserteur',),
    # « CongéExp » supprimé : tout congé = CongéAdmin (seule position congé du fichier Access).
    'conge_admin': ('CongéAdmin',),
    'mission': ('Mission',), 'malade': ('Malade', 'Congé maladie'),
    'inst_mr': ('Inst Mise Route',), 'stage_local': ('StageLocal', 'Stage local'),
    'stage_ex': ('StageEx', 'Stage extérieur'), 'punis': ('Punis',), 'prison_ma': ('Prison MA',),
}


def normalized_label(label):
    return ''.join(c for c in unicodedata.normalize('NFKD', ' '.join((label or '').split()).casefold())
                   if not unicodedata.combining(c))


_BY_LABEL = {normalized_label(label): code for code, labels in LABELS.items() for label in labels}
_BY_LABEL[normalized_label('En mission')] = 'mission'


def position_code(label):
    return _BY_LABEL.get(normalized_label(label))


def same_position(left, right):
    """Deux libellés désignent-ils la même position ? (« Stage interne » = « StageInterne »).

    Comparaison par code métier quand les deux sont reconnus, sinon par libellé
    normalisé (casse, accents, espaces). Ne crée ni n'invente aucune position.
    """
    a, b = position_code(left), position_code(right)
    if a is not None and b is not None:
        return a == b
    return normalized_label(left) == normalized_label(right)


def is_present_label(label):
    """Libellé de la position « Présent » (avec ou sans accent, « Présent au corps »)."""
    return position_code(label) == 'present'


def canonical_position_label(label):
    """Canonical spelling for a business position, including legacy mission data."""
    value = (label or '').strip()
    if position_code(value) == 'mission':
        return 'Mission'
    return value
