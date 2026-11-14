"""Import Access TabDetachement → fiche détachement (DateDet, Autorite, Lieu, RefNds)."""
from datetime import date

from sme_gend.services.mysql_access_numerique_import import import_detachements_from_access


class _Cursor:
    """Base minimale : agents, positions du mois et fiches de position."""

    def __init__(self, positions, events):
        self.positions = positions          # agent_id -> libellé de position du mois
        self.events = events                # liste de dicts agent_position_event
        self._result = []

    def execute(self, sql, params=()):
        q = " ".join(sql.split())
        if q.startswith("SELECT id FROM agent WHERE legacy_access_id"):
            self._result = [(int(params[0]),)] if params[0].isdigit() else []
        elif q.startswith("SELECT agent_id, position_admin_libelle FROM carriere_situation"):
            self._result = list(self.positions.items())
        elif q.startswith("SELECT id, import_lot_id FROM agent_position_event") and "date_debut=%s" in q:
            aid, day = params
            found = [e for e in self.events if e["agent_id"] == aid and e["date_debut"] == day]
            self._result = [(found[-1]["id"], found[-1]["import_lot_id"])] if found else []
        elif q.startswith("SELECT id, import_lot_id FROM agent_position_event"):
            aid, last = params
            found = [e for e in self.events if e["agent_id"] == aid and e["date_debut"] <= last and e["date_fin"] is None]
            self._result = [(found[-1]["id"], found[-1]["import_lot_id"])] if found else []
        elif q.startswith("UPDATE agent_position_event SET autorite"):
            autorite, lieu, reference, lot, eid = params
            event = next(e for e in self.events if e["id"] == eid)
            event.update(autorite=autorite, lieu=lieu, reference=reference, import_lot_id=lot, date_fin=None)
        elif q.startswith("INSERT INTO agent_position_event"):
            aid, day, lieu, autorite, reference, month, lot = params
            self.events.append(dict(id=len(self.events) + 100, agent_id=aid, date_debut=day, date_fin=None,
                                    lieu=lieu, autorite=autorite, reference=reference, import_lot_id=lot))
        elif q.startswith("UPDATE agent_position_event SET date_fin"):
            end, first, *agents = params
            for e in self.events:
                if (e["agent_id"] in agents and e["import_lot_id"] is not None
                        and e["date_fin"] is None and e["date_debut"] < first):
                    e["date_fin"] = end
        else:
            raise AssertionError(q)

    def fetchone(self):
        return self._result[0] if self._result else None

    def fetchall(self):
        return self._result


ACCESS = [
    ("1", "Brazzaville", "EMP-PR", "001199/PR/MDN", "07/08/2014"),   # nouveau détachement
    ("2", "Pointe-Noire", "DGFE", "NDS 7", "10/10/2023"),           # fiche saisie dans l'app : intacte
    ("3", "Brazzaville", "CNS", "NDS 9", "02/03/2024"),             # agent non détaché ce mois : ignoré
]


def _pull(sql):
    assert sql == "SELECT ID, Lieu, Autorite, RefNds, DateDet FROM TabDetachement"
    return ACCESS, None


def test_import_creates_one_fiche_per_detachment_with_access_fields():
    manual = dict(id=1, agent_id=2, date_debut=date(2023, 10, 10), date_fin=None, lieu=None,
                  autorite="SAISIE", reference=None, import_lot_id=None)
    old = dict(id=2, agent_id=4, date_debut=date(2020, 1, 1), date_fin=None, lieu="X",
               autorite="Y", reference=None, import_lot_id=5)
    cur = _Cursor({1: "Détaché", 2: "Détaché", 3: "Présent", 4: "Présent"}, [manual, old])
    n = import_detachements_from_access(cur, _pull, mois="2026-05", sme_periode_id=1, import_lot_id=9)
    assert n == 1
    created = cur.events[-1]
    assert (created["agent_id"], created["date_debut"], created["autorite"], created["lieu"],
            created["reference"], created["import_lot_id"]) == (
        1, date(2014, 8, 7), "EMP-PR", "Brazzaville", "001199/PR/MDN", 9)
    assert manual["autorite"] == "SAISIE"       # saisie de l'application conservée
    assert old["date_fin"] == date(2026, 4, 30)  # retour de détachement : fiche importée close
    assert not any(e["agent_id"] == 3 for e in cur.events)

    # Le mois suivant répète la même fiche : mise à jour, pas de doublon.
    again = import_detachements_from_access(cur, _pull, mois="2026-06", sme_periode_id=2, import_lot_id=10)
    assert again == 1
    assert sum(1 for e in cur.events if e["agent_id"] == 1) == 1
    assert cur.events[-1]["import_lot_id"] == 10


def test_old_archives_without_table_are_skipped():
    cur = _Cursor({}, [])
    assert import_detachements_from_access(cur, lambda sql: ([], "absent"), mois="2026-05",
                                           sme_periode_id=1, import_lot_id=9) == 0
