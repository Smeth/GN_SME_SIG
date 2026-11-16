"""Annulation exacte d'une saisie Edition SME qui touche l'historique daté (Ctrl+Z).

Position, grade, affectation, diplôme : chaque saisie écrit aussi l'historique.

Un changement de position écrit plus que la cellule : fiche complémentaire
(mission, maladie, stage, congé, désertion, punition…), événements datés et
projection de la position sur les mois de carrière. Revenir seulement sur la
cellule laissait ces fiches en base : l'agent redevenait « Présent » tout en
restant listé dans les Missions, Malades ou Stages du mois.

On photographie donc, dans la transaction du changement, toutes les lignes
datées de l'agent avant et après l'écriture. L'annulation restaure exactement
l'état d'avant, dans une seule transaction, après avoir vérifié que rien n'a
été modifié entre-temps.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any

from sme_gend.repositories.mysql_connection import MySQLConnection

DATED_TABLES = (
    "agent_mission",
    "agent_malade",
    "parcours_stage",
    "agent_conge",
    "agent_desertion",
    "agent_position_event",
    "agent_affectation",
    "agent_passation_grade",
    "agent_diplome",
)

Rows = dict[int, dict[str, Any]]


@dataclass
class PositionState:
    agent_id: int
    tables: dict[str, Rows]
    careers: Rows


@dataclass
class PositionUndo:
    """Différence produite par un changement de position, réversible."""

    agent_id: int
    before: PositionState
    after: PositionState
    touched: dict[str, set[int]] = field(default_factory=dict)
    touched_careers: set[int] = field(default_factory=set)

    @property
    def empty(self) -> bool:
        return not self.touched_careers and not any(self.touched.values())


def capture_position_state(settings, carriere_id) -> PositionState:
    """Lignes datées et positions de carrière de l'agent de ``carriere_id``."""
    with MySQLConnection(settings).connect() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT agent_id FROM carriere_situation WHERE id=%s", (int(carriere_id),))
            found = cur.fetchone()
            if not found:
                raise ValueError("Ligne de carrière introuvable.")
            agent_id = int(found[0])
            tables: dict[str, Rows] = {}
            for table in DATED_TABLES:
                cur.execute(f"SELECT * FROM {table} WHERE agent_id=%s FOR UPDATE", (agent_id,))
                names = [d[0] for d in cur.description]
                tables[table] = {int(r[names.index("id")]): dict(zip(names, r)) for r in cur.fetchall()}
            # Ligne du mois complète : une fiche peut écrire la position, l'affectation
            # (détachement) ou une fiche portée par la ligne (punition, mise en route).
            cur.execute("SELECT * FROM carriere_situation WHERE agent_id=%s FOR UPDATE", (agent_id,))
            names = [d[0] for d in cur.description]
            careers = {int(r[names.index("id")]): dict(zip(names, r)) for r in cur.fetchall()}
    return PositionState(agent_id, tables, careers)


def diff_position_state(before: PositionState, after: PositionState) -> PositionUndo:
    if before.agent_id != after.agent_id:
        raise ValueError("Photographies de deux agents différents.")
    touched = {}
    for table in DATED_TABLES:
        old, new = before.tables.get(table, {}), after.tables.get(table, {})
        keys = {k for k in old.keys() | new.keys() if old.get(k) != new.get(k)}
        if keys:
            touched[table] = keys
    careers = {k for k in before.careers.keys() | after.careers.keys()
               if before.careers.get(k) != after.careers.get(k)}
    return PositionUndo(before.agent_id, before, after, touched, careers)


def _assert_unchanged_since(undo: PositionUndo, current: PositionState) -> None:
    for table, keys in undo.touched.items():
        expected, now = undo.after.tables.get(table, {}), current.tables.get(table, {})
        if any(expected.get(k) != now.get(k) for k in keys):
            raise ValueError("Les fiches datées de l'agent ont été modifiées depuis ; "
                             "annulation impossible. Corrigez depuis le dossier.")
    if any(undo.after.careers.get(k) != current.careers.get(k) for k in undo.touched_careers):
        raise ValueError("La ligne de l'agent a été modifiée depuis ; annulation impossible.")


def revert_position_change(settings, undo: PositionUndo, *, carriere_id) -> None:
    """Restaure l'état d'avant le changement. Doit être appelé dans ``_personnel_write``."""
    current = capture_position_state(settings, carriere_id)
    if current.agent_id != undo.agent_id:
        raise ValueError("La ligne ne correspond plus au même agent.")
    _assert_unchanged_since(undo, current)
    restored: list[tuple[str, int, Any, Any]] = []
    with MySQLConnection(settings).connect() as conn:
        with conn.cursor() as cur:
            # Événements datés d'abord : ils référencent les fiches par leur libellé seulement.
            for table in reversed(DATED_TABLES):
                for key in sorted(undo.touched.get(table, ())):
                    old = undo.before.tables.get(table, {}).get(key)
                    now = current.tables.get(table, {}).get(key)
                    if old is None:
                        cur.execute(f"DELETE FROM {table} WHERE id=%s", (key,))
                    elif now is None:
                        cols = list(old)
                        cur.execute(
                            f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join(['%s'] * len(cols))})",
                            tuple(old[c] for c in cols),
                        )
                    else:
                        cols = [c for c in old if c != "id"]
                        cur.execute(
                            f"UPDATE {table} SET {', '.join(f'{c}=%s' for c in cols)} WHERE id=%s",
                            (*(old[c] for c in cols), key),
                        )
                    restored.append((table, key, now, old))
            for cid in sorted(undo.touched_careers):
                old = undo.before.careers.get(cid)
                now = current.careers.get(cid)
                if old is None or now is None:
                    continue
                cols = [c for c in old if c != "id" and old.get(c) != now.get(c)]
                if cols:
                    cur.execute(
                        f"UPDATE carriere_situation SET {', '.join(f'{c}=%s' for c in cols)} WHERE id=%s",
                        (*(old[c] for c in cols), cid),
                    )
    _journal(settings, undo.agent_id, restored)


def _journal(settings, agent_id, restored) -> None:
    from sme_gend.services.temporal_changes import (
        SOURCE_COMPONENTS,
        acknowledge_projection,
        record_source_change,
        temporal_capability_enabled,
    )

    if not restored or not temporal_capability_enabled(settings):
        return
    for table, key, now, old in restored:
        request = record_source_change(settings, agent_id, table, key, now, old,
                                       reason="edition_sme_undo", enabled=True)
        if request:
            acknowledge_projection(settings, agent_id, SOURCE_COMPONENTS[table], request)


@contextmanager
def tracked_change(settings, carriere_id, sink):
    """Copie avant/après de l'historique d'un agent, pour Ctrl+Z d'une action groupée.

    À utiliser DANS la transaction de l'agent (``_personnel_write``). Sans ``sink``,
    ne fait rien. Le résultat n'est rangé dans ``sink`` qu'une fois l'écriture finie.
    """
    if sink is None:
        yield
        return
    before = capture_position_state(settings, carriere_id)
    yield
    undo = diff_position_state(before, capture_position_state(settings, carriere_id))
    if not undo.empty:
        sink[str(carriere_id)] = undo
