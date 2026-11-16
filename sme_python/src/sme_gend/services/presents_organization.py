"""Explicit organization drafts; reference links and month assignments save atomically."""
from copy import deepcopy
from dataclasses import dataclass, field

from sme_gend.repositories.reference_collection_guard import fingerprint
from sme_gend.services.liste_present_rg_template import is_company_member, is_rg_compagnie


@dataclass
class Unit:
    id: int
    structure_id: int
    label: str
    parent: int | None = None
    leaf_id: int | None = None


@dataclass
class OrganizationDraft:
    structures: dict[int, tuple[str, str]]
    units: dict[int, Unit]
    structure_order: list[int]
    order: list[int]

    def siblings(self, key):
        if key[0] == 'structure':
            return [('structure', sid) for sid in self.structure_order]
        unit = self.units[key[1]]
        return [('unit', uid) for uid in self.order
                if self.units[uid].structure_id == unit.structure_id and self.units[uid].parent == unit.parent]

    def move(self, key, target, position, mode):
        """A gap reorders siblings; attachment mode requires dropping ON a parent."""
        if key == target:
            raise ValueError('Une unité ne peut pas être déposée sur elle-même.')
        if mode == 'order':
            siblings = self.siblings(key)
            if target not in siblings or position not in ('before', 'after'):
                raise ValueError("Mode Ordre : déposez entre deux lignes du même niveau.")
            sequence = self.structure_order if key[0] == 'structure' else self.order
            sequence.remove(key[1])
            sequence.insert(sequence.index(target[1]) + (position == 'after'), key[1])
            return
        if mode != 'attach' or key[0] != 'unit' or position != 'on':
            raise ValueError('Mode Rattachement : déposez une subdivision sur sa structure ou une brigade sur sa compagnie.')
        source = self.units[key[1]]
        if target[0] == 'structure':
            structure_id, parent = target[1], None
        else:
            company = self.units[target[1]]
            structure_id, parent = company.structure_id, company.id
            code = self.structures[structure_id][0]
            if not code.startswith('RG-') or not is_rg_compagnie(company.label):
                raise ValueError('La cible doit être une compagnie territoriale d’une région.')
            if not is_company_member(source.label):
                raise ValueError('Seule une brigade ou un peloton (PSIG) peut être rattaché à une compagnie.')
            if any(unit.parent == source.id for unit in self.units.values()):
                raise ValueError('Une unité avec des enfants ne peut pas être rattachée comme brigade.')
        moving = [source] + [unit for unit in self.units.values() if unit.parent == source.id]
        moving_ids = {unit.id for unit in moving}
        if parent in moving_ids:
            raise ValueError('Ce rattachement créerait un cycle.')
        for unit in moving:
            if any(other.id not in moving_ids and other.structure_id == structure_id
                   and (other.label.strip().casefold() == unit.label.strip().casefold()
                        or (unit.leaf_id is not None and other.leaf_id == unit.leaf_id))
                   for other in self.units.values()):
                raise ValueError('Une subdivision de même nom ou nomenclature existe déjà dans la structure cible.')
        for unit in moving:
            unit.structure_id = structure_id
        source.parent = parent
        for unit in moving:
            self.order.remove(unit.id)
        if parent is not None:
            index = self.order.index(parent) + 1
            while index < len(self.order) and self.units[self.order[index]].parent == parent:
                index += 1
        else:
            index = len(self.order)
        self.order[index:index] = [unit.id for unit in moving]

    def validate(self, original):
        if self.structures != original.structures or set(self.units) != set(original.units):
            raise ValueError('Les structures et subdivisions doivent être conservées.')
        if len(self.structure_order) != len(self.structures) or set(self.structure_order) != set(self.structures):
            raise ValueError('Ordre des structures invalide.')
        if len(self.order) != len(self.units) or set(self.order) != set(self.units):
            raise ValueError('Ordre des subdivisions invalide.')
        for uid, unit in self.units.items():
            if (unit.id != uid or unit.label != original.units[uid].label
                or unit.leaf_id != original.units[uid].leaf_id or unit.structure_id not in self.structures):
                raise ValueError('Subdivision modifiée ou structure inconnue.')
            if unit.structure_id != original.units[uid].structure_id and any(
                other.id != uid and other.structure_id == unit.structure_id
                and (other.label.strip().casefold() == unit.label.strip().casefold()
                     or (unit.leaf_id is not None and other.leaf_id == unit.leaf_id))
                for other in self.units.values()
            ):
                raise ValueError('Une subdivision de même nom existe déjà dans la structure cible.')
            if unit.parent is not None:
                parent = self.units.get(unit.parent)
                if (parent is None or parent.id == uid or parent.parent is not None
                    or parent.structure_id != unit.structure_id
                    or not self.structures[unit.structure_id][0].startswith('RG-')
                    or not is_rg_compagnie(parent.label) or not is_company_member(unit.label)):
                    raise ValueError('Rattachement brigade–compagnie invalide.')

    def summary(self, original):
        lines = []
        if self.structure_order != original.structure_order:
            lines.append('Ordre des structures modifié.')
        if self.order != original.order:
            lines.append('Ordre des subdivisions modifié.')
        for uid in self.order:
            unit, old = self.units[uid], original.units[uid]
            if (unit.structure_id, unit.parent) != (old.structure_id, old.parent):
                destination = self.units[unit.parent].label if unit.parent else self.structures[unit.structure_id][0]
                lines.append(f'{unit.label} → {destination}')
        return lines


@dataclass
class OrganizationSnapshot:
    month: str
    database: tuple
    revision: str
    draft: OrganizationDraft
    periods: object = field(repr=False)


class PresentsOrganizationService:
    def __init__(self, settings):
        self.settings = settings

    def _read(self, current=False):
        from sme_gend.repositories.mysql_connection import MySQLConnection
        suffix = ' FOR SHARE' if current else ''
        with MySQLConnection(self.settings).connect(read_only=not current) as conn:
            with conn.cursor() as cur:
                cur.execute('SELECT id,code,designation,ordre_tri FROM ref_structure ORDER BY ordre_tri,id' + suffix)
                structures = tuple(cur.fetchall())
                cur.execute('SELECT id,structure_id,libelle,ordre_tri,noeud_feuille_id,actif FROM ref_subdivision_arme ORDER BY ordre_tri,id' + suffix)
                units = tuple(cur.fetchall())
                cur.execute('SELECT id,structure_id,parent_id,rsa_id,titre,ordre_tri,actif FROM structure_organigram_node ORDER BY id' + suffix)
                nodes = tuple(cur.fetchall())
                cur.execute("SELECT payload FROM app_config WHERE config_key='liste_present_layout'" + suffix)
                row = cur.fetchone()
        return structures, units, nodes, row[0] if row else None

    def load(self):
        from sme_gend.config.liste_generale_scope import resolve_liste_view_mois
        from sme_gend.repositories.mysql_connection import mysql_database_key, mysql_read_snapshot
        from sme_gend.services.active_month_guard import load_active_month_snapshot
        month = resolve_liste_view_mois(self.settings)
        if not month:
            raise ValueError('Sélectionnez un mois SME avant d’organiser les unités.')
        with mysql_read_snapshot(self.settings):
            periods = load_active_month_snapshot(self.settings)
            rows = self._read()
        structures = {r[0]: (r[1], r[2] or r[1]) for r in rows[0]}
        units = {r[0]: Unit(r[0], r[1], r[2] or '', leaf_id=r[4]) for r in rows[1] if r[5] and r[1] in structures}
        nodes = {r[0]: r for r in rows[2] if r[6]}
        for node in nodes.values():
            parent = nodes.get(node[2])
            if node[3] in units and parent and parent[3] in units:
                units[node[3]].parent = parent[3]
        draft = OrganizationDraft(structures, units, list(structures), list(units))
        from sme_gend.models.liste_layout import ListeLayoutConfig
        from sme_gend.services.shared_config_write import decode_payload
        cfg = ListeLayoutConfig.from_dict(decode_payload(rows[3])) if rows[3] is not None else ListeLayoutConfig()
        code_ids = {pair[0]: sid for sid, pair in structures.items()}
        structure_order, unit_order = [], []
        for section in sorted(cfg.sections, key=lambda section: section.order):
            sid = code_ids.get(section.structure_code)
            if sid is None or sid in structure_order:
                continue
            structure_order.append(sid)
            for label in section.subdivision_order or []:
                unit_order.extend(uid for uid, unit in units.items()
                                  if unit.structure_id == sid and unit.label == label and uid not in unit_order)
        draft.structure_order = structure_order + [sid for sid in structures if sid not in structure_order]
        draft.order = unit_order + [uid for uid in units if uid not in unit_order]
        draft.validate(draft)
        return OrganizationSnapshot(month, mysql_database_key(self.settings), fingerprint(rows), draft, periods)

    def save(self, snapshot, draft):
        from sme_gend.services.action_permissions import assert_any_permission
        from sme_gend.config.liste_generale_scope import resolve_liste_view_mois
        from sme_gend.repositories.mysql_connection import MySQLConnection, mysql_database_key
        from sme_gend.repositories.reference_write_guard import ReferenceConflictError
        from sme_gend.services.active_month_guard import period_state_write
        from sme_gend.services.sme_editing_policy import evaluate_editing_state, invalidate_editing_state_cache
        from sme_gend.services.shared_reference_write import mark_reference_write
        from sme_gend.services.layout_config_service import LayoutConfigService
        from sme_gend.services.business_audit import record_business_action
        assert_any_permission('structures.codes')
        assert_any_permission('effectifs.layout')
        if not isinstance(snapshot, OrganizationSnapshot) or snapshot.database != mysql_database_key(self.settings):
            raise ValueError('Version d’organisation indisponible. Rechargez.')
        draft.validate(snapshot.draft)
        if resolve_liste_view_mois(self.settings) != snapshot.month:
            raise ReferenceConflictError('Le mois consulté a changé. Rechargez l’organisation.')
        with period_state_write(self.settings, expected=snapshot.periods, reason='organization', mois=snapshot.month):
            invalidate_editing_state_cache()
            state = evaluate_editing_state(self.settings, view_mois=snapshot.month)
            if state.locked:
                raise ValueError(state.detail)
            rows = self._read(current=True)
            if fingerprint(rows) != snapshot.revision:
                raise ReferenceConflictError('L’organisation ou la mise en page a changé sur un autre poste. Rechargez avant d’enregistrer.')
            final_leaves = set()
            for row in rows[1]:
                sid = draft.units[row[0]].structure_id if row[0] in draft.units else row[1]
                if row[4] is not None:
                    key = (sid, row[4])
                    if key in final_leaves:
                        raise ValueError('Cette nomenclature est déjà rattachée à la structure cible, éventuellement désactivée.')
                    final_leaves.add(key)
            layout_service = LayoutConfigService(self.settings)
            cfg = layout_service.load(read_only=True)
            with MySQLConnection(self.settings).connect() as conn:
                with conn.cursor() as cur:
                    for rank, sid in enumerate(draft.structure_order):
                        cur.execute('UPDATE ref_structure SET ordre_tri=%s WHERE id=%s', (rank, sid))
                    by_rsa = {}
                    for node in rows[2]:
                        if node[3] is not None and node[6]:
                            if node[3] in by_rsa:
                                raise ValueError('Une subdivision apparaît plusieurs fois dans l’organigramme existant.')
                            by_rsa[node[3]] = node[0]
                    def node_for(uid):
                        if uid not in by_rsa:
                            unit = draft.units[uid]
                            cur.execute('INSERT INTO structure_organigram_node(structure_id,parent_id,titre,rsa_id,ordre_tri,actif) '
                                        'VALUES(%s,NULL,%s,%s,%s,1)',
                                        (unit.structure_id, unit.label, uid, draft.order.index(uid)))
                            by_rsa[uid] = cur.lastrowid
                        return by_rsa[uid]
                    for rank, uid in enumerate(draft.order):
                        unit, old = draft.units[uid], snapshot.draft.units[uid]
                        cur.execute('UPDATE ref_subdivision_arme SET structure_id=%s,ordre_tri=%s WHERE id=%s',
                                    (unit.structure_id, rank, uid))
                        if unit.structure_id != old.structure_id:
                            code = draft.structures[unit.structure_id][0]
                            cur.execute('UPDATE carriere_situation c JOIN sme_periode p ON p.id=c.sme_periode_id '
                                        'SET c.structure_id=%s,c.structure_code=%s '
                                        'WHERE p.annee_mois=%s AND c.subdivision_arme_id=%s',
                                        (unit.structure_id, code, snapshot.month, uid))
                        if unit.parent != old.parent or unit.structure_id != old.structure_id:
                            nid = node_for(uid)
                            parent_id = node_for(unit.parent) if unit.parent else None
                            cur.execute('UPDATE structure_organigram_node SET structure_id=%s,parent_id=%s,ordre_tri=%s WHERE id=%s',
                                        (unit.structure_id, parent_id, rank, nid))
                        elif uid in by_rsa:
                            cur.execute('UPDATE structure_organigram_node SET ordre_tri=%s WHERE id=%s', (rank, by_rsa[uid]))
            for section in cfg.sections:
                sid = next((sid for sid, pair in draft.structures.items() if pair[0] == section.structure_code), None)
                if sid is None:
                    continue
                section.order = draft.structure_order.index(sid)
                ids = [uid for uid in draft.order if draft.units[uid].structure_id == sid and draft.units[uid].parent is None]
                ids = [item for uid in ids for item in [uid] + [child for child in draft.order if draft.units[child].parent == uid]]
                labels = [draft.units[uid].label for uid in ids]
                # Retain template-only rubric labels; remove labels moved elsewhere.
                original_labels = {unit.label for unit in snapshot.draft.units.values()}
                extra = [label for label in (section.subdivision_order or []) if label not in original_labels]
                section.subdivision_order = labels + extra
                section.subdivision_rsa_order = ids
                section.subdivision_parents = {draft.units[uid].label: draft.units[draft.units[uid].parent].label
                                               for uid in ids if draft.units[uid].parent is not None}
            layout_service.save(cfg)
            mark_reference_write(True)
            record_business_action(self.settings, action='organization_saved', module='reference',
                                   entity_id=snapshot.month, mois=snapshot.month,
                                   before=None, after={'organization': draft.summary(snapshot.draft)})
        return True
