"""Colonne Fonction (Édition SME) : rattachement structure et création de fonction."""

from __future__ import annotations

from dataclasses import replace

import pytest

from sme_gend.models.liste_generale import ListeGeneraleRow
from sme_gend.ui.views.edition_sme_view import _COL_IDX, _EditionModel


def _row(**kw) -> ListeGeneraleRow:
    base = ListeGeneraleRow(
        id="1", noms="DUPONT", date_naissance=None, lieu_naissance=None,
        grade="MDL", date_grade=None, date_service=None, ndecision=None,
        matricule_militaire=None, matricule_solde=None, position_admin="Présent",
        fonction="Commandant de brigade", subdivision_arme=None, diplome=None,
        date_obtention=None, structure="BRIG-A", obs=None, ordre_tri=None,
        presseance=None,
    )
    return replace(base, **kw)


class _Personnel:
    def __init__(self) -> None:
        self.saved: list[ListeGeneraleRow] = []

    def update_personnel(self, _before, after) -> None:
        self.saved.append(after)


@pytest.fixture(autouse=True)
def _no_history_database(monkeypatch):
    # Option C : la saisie photographie l'historique daté pour Ctrl+Z ; pas de base ici.
    from contextlib import nullcontext
    from sme_gend.services.position_change_undo import PositionState
    monkeypatch.setattr("sme_gend.services.position_change_undo.capture_position_state",
                        lambda settings, carriere_id: PositionState(1, {}, {}))
    monkeypatch.setattr("sme_gend.services.personnel_service._personnel_write",
                        lambda *a, **kw: nullcontext())


@pytest.fixture
def links(monkeypatch):
    calls: list[tuple[str, str]] = []

    class _Ref:
        def __init__(self, _settings) -> None:
            pass

        def fonction_ensure_structure_link(self, sc, fn) -> None:
            calls.append((sc, fn))

    import sme_gend.services.referentiel_service as mod

    monkeypatch.setattr(mod, "ReferentielService", _Ref)
    return calls


def _model(row: ListeGeneraleRow) -> tuple[_EditionModel, _Personnel]:
    personnel = _Personnel()
    model = _EditionModel()
    model.load([row], None, [], [], [], [], personnel=personnel, settings=object())
    return model, personnel


def test_structure_change_does_not_link_fonction_to_new_structure(links) -> None:
    model, personnel = _model(_row())
    idx = model.index(0, _COL_IDX["structure"])
    assert model.setData(idx, "EM-B")
    assert personnel.saved[-1].structure == "EM-B"
    assert links == []


def test_fonction_change_links_to_current_structure(links) -> None:
    model, _ = _model(_row())
    idx = model.index(0, _COL_IDX["fonction"])
    assert model.setData(idx, "Adjoint")
    assert links == [("BRIG-A", "Adjoint")]


def test_fonction_entry_prompt_can_cancel_or_canonicalize(links) -> None:
    model, personnel = _model(_row())
    idx = model.index(0, _COL_IDX["fonction"])
    model.fonction_entry_prompt = lambda _row, _typed: None
    assert not model.setData(idx, "Inconnue")
    assert personnel.saved == []
    model.fonction_entry_prompt = lambda _row, typed: typed.capitalize()
    assert model.setData(idx, "adjoint")
    assert personnel.saved[-1].fonction == "Adjoint"


class _PersonnelWithList(_Personnel):
    def __init__(self, rows: list[ListeGeneraleRow]) -> None:
        super().__init__()
        self.rows = {r.id: r for r in rows}
        self.motifs: list[str | None] = []

    def liste_complete(self) -> list[ListeGeneraleRow]:
        return list(self.rows.values())

    def get_by_id(self, row_id: str) -> ListeGeneraleRow | None:
        return self.rows.get(row_id)

    def update_personnel(self, before, after, *, edit_motif=None) -> None:
        super().update_personnel(before, after)
        self.motifs.append(edit_motif)
        self.rows[after.id] = after


def _occupied_model(monkeypatch):
    from contextlib import nullcontext

    import sme_gend.services.personnel_service as ps

    monkeypatch.setattr(ps, "_personnel_write", lambda *_a, **_k: nullcontext())
    holder = _row(id="1", noms="DUPONT", fonction="Secrétaire")
    newcomer = _row(id="2", noms="MARTIN", fonction=None)
    personnel = _PersonnelWithList([holder, newcomer])
    model = _EditionModel()
    model.load([holder, newcomer], None, [], [], [], [], personnel=personnel, settings=object())
    return model, personnel


def test_occupied_fonction_replace_moves_fonction(links, monkeypatch) -> None:
    model, personnel = _occupied_model(monkeypatch)
    asked: list[list] = []
    model.fonction_replace_prompt = lambda _r, _f, occ: asked.append(occ) or True
    assert model.setData(model.index(1, _COL_IDX["fonction"]), "Secrétaire")
    assert [o.row_id for o in asked[0]] == ["1"]
    assert personnel.rows["1"].fonction is None
    assert personnel.rows["2"].fonction == "Secrétaire"
    assert model._rows[0].fonction is None and model._rows[1].fonction == "Secrétaire"
    assert "MARTIN" in (personnel.motifs[0] or "")


def test_occupied_fonction_cancel_changes_nothing(links, monkeypatch) -> None:
    model, personnel = _occupied_model(monkeypatch)
    model.fonction_replace_prompt = lambda *_a: False
    assert not model.setData(model.index(1, _COL_IDX["fonction"]), "Secrétaire")
    assert personnel.saved == []
    assert personnel.rows["1"].fonction == "Secrétaire"


def _moving_model(monkeypatch):
    from contextlib import nullcontext

    import sme_gend.services.personnel_service as ps

    monkeypatch.setattr(ps, "_personnel_write", lambda *_a, **_k: nullcontext())
    holder = _row(id="1", noms="DUPONT", fonction="Secrétaire", structure="BRIG-B")
    mover = _row(id="2", noms="MARTIN", fonction="Secrétaire", structure="BRIG-A")
    personnel = _PersonnelWithList([holder, mover])
    model = _EditionModel()
    model.load([holder, mover], None, [], [], [], [], personnel=personnel, settings=object())
    return model, personnel




# ── Règle : une mutation n'emporte jamais la fonction ─────────────────────────


def test_single_structure_change_drops_fonction_and_undo_restores(links, monkeypatch) -> None:
    model, personnel = _moving_model(monkeypatch)
    assert model.setData(model.index(1, _COL_IDX["structure"]), "BRIG-B")
    assert personnel.rows["2"].structure == "BRIG-B"
    assert personnel.rows["2"].fonction is None
    assert model._rows[1].fonction is None
    assert personnel.rows["1"].fonction == "Secrétaire"  # titulaire de BRIG-B intact
    assert links == []
    model.undo_last()
    assert personnel.rows["2"].structure == "BRIG-A"
    assert personnel.rows["2"].fonction == "Secrétaire"


def test_single_subdivision_change_drops_fonction(links, monkeypatch) -> None:
    model, personnel = _moving_model(monkeypatch)
    model._rows[1] = personnel.rows["2"] = replace(model._rows[1], subdivision_arme="Section 1")
    assert model.setData(model.index(1, _COL_IDX["subdivision_arme"]), "Section 2")
    assert personnel.rows["2"].fonction is None


def test_completing_empty_affectation_keeps_fonction(links, monkeypatch) -> None:
    model, personnel = _moving_model(monkeypatch)
    assert model.setData(model.index(1, _COL_IDX["subdivision_arme"]), "Section 1")
    assert personnel.rows["2"].fonction == "Secrétaire"


def test_bulk_structure_change_drops_fonctions(links, monkeypatch) -> None:
    model, personnel = _moving_model(monkeypatch)
    updated, _unchanged, errors = model.bulk_set_field([0, 1], "structure", "BRIG-C")
    assert errors == [] and updated == 2
    assert personnel.rows["1"].fonction is None
    assert personnel.rows["2"].fonction is None
    assert all(r.structure == "BRIG-C" and r.fonction is None for r in model._rows)
    model.undo_last()
    model.undo_last()
    assert {personnel.rows["1"].fonction, personnel.rows["2"].fonction} == {"Secrétaire"}


def test_mutation_rule() -> None:
    from types import SimpleNamespace as R

    from sme_gend.services.mutation_fonction_rule import fonction_after_mutation, is_mutation

    before = R(structure="BRIG-A", subdivision_arme="S1", fonction="Chef")
    assert fonction_after_mutation(before, R(structure="BRIG-B", subdivision_arme="S1", fonction="Chef")) is None
    assert fonction_after_mutation(before, R(structure="BRIG-A", subdivision_arme="S2", fonction="chef")) is None
    # Nouvelle fonction choisie explicitement en même temps que la mutation : conservée.
    assert fonction_after_mutation(before, R(structure="BRIG-B", subdivision_arme="S1", fonction="Adjoint")) == "Adjoint"
    # Pas de mutation (casse / accents seulement, ou complément d'une valeur vide).
    assert fonction_after_mutation(before, R(structure="brig-a", subdivision_arme="s1", fonction="Chef")) == "Chef"
    assert not is_mutation(None, None, "BRIG-A", "S1")
