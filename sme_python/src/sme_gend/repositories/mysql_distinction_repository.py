"""Référentiels ref_medaille et ref_decoration."""

from __future__ import annotations

from sme_gend.config.settings import Settings
from sme_gend.models.distinction_ref import DistinctionRefRow
from sme_gend.repositories.mysql_common import BaseMySQLRepository

_MED_COLS = (
    "id, code, libelle_court, libelle_long, categorie, ordre_preseance, actif"
)
_DEC_COLS = _MED_COLS


class MySQLDistinctionRepository(BaseMySQLRepository):
    def table_ready(self) -> bool:
        try:
            with self._connect(read_only=True) as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        SELECT 1 FROM information_schema.tables
                        WHERE table_schema = DATABASE()
                          AND table_name IN ('ref_medaille', 'ref_decoration', 'agent_distinction')
                        LIMIT 1
                        """
                    )
                    return cur.fetchone() is not None
        except Exception:
            return False

    def list_medailles(self, *, actif_only: bool = False) -> list[DistinctionRefRow]:
        sql = f"SELECT {_MED_COLS} FROM ref_medaille"
        if actif_only:
            sql += " WHERE actif = 1"
        sql += " ORDER BY ordre_preseance IS NULL, ordre_preseance, libelle_court, code"
        with self._connect(read_only=True) as conn:
            with conn.cursor() as cur:
                cur.execute(sql)
                return [DistinctionRefRow.from_sequence(r) for r in cur.fetchall()]

    def list_decorations(self, *, actif_only: bool = False) -> list[DistinctionRefRow]:
        sql = f"SELECT {_DEC_COLS} FROM ref_decoration"
        if actif_only:
            sql += " WHERE actif = 1"
        sql += " ORDER BY ordre_preseance IS NULL, ordre_preseance, libelle_court, code"
        with self._connect(read_only=True) as conn:
            with conn.cursor() as cur:
                cur.execute(sql)
                return [DistinctionRefRow.from_sequence(r) for r in cur.fetchall()]

    def insert_medaille(
        self,
        *,
        code: str,
        libelle_court: str | None,
        libelle_long: str | None = None,
        categorie: str | None = None,
        ordre_preseance: int | None = None,
        actif: bool = True,
    ) -> int:
        c = (code or "").strip()
        if not c:
            raise ValueError("Le code médaille est obligatoire.")
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO ref_medaille (
                      code, libelle_court, libelle_long, categorie, ordre_preseance, actif
                    ) VALUES (%s, %s, %s, %s, %s, %s)
                    """,
                    (
                        c,
                        (libelle_court or "").strip() or None,
                        (libelle_long or "").strip() or None,
                        (categorie or "").strip() or None,
                        ordre_preseance,
                        1 if actif else 0,
                    ),
                )
                return int(cur.lastrowid)

    def update_medaille(
        self,
        ref_id: int,
        *,
        code: str,
        libelle_court: str | None,
        libelle_long: str | None = None,
        categorie: str | None = None,
        ordre_preseance: int | None = None,
        actif: bool = True,
    ) -> None:
        c = (code or "").strip()
        if not c:
            raise ValueError("Le code médaille est obligatoire.")
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE ref_medaille SET
                      code=%s, libelle_court=%s, libelle_long=%s,
                      categorie=%s, ordre_preseance=%s, actif=%s
                    WHERE id=%s
                    """,
                    (
                        c,
                        (libelle_court or "").strip() or None,
                        (libelle_long or "").strip() or None,
                        (categorie or "").strip() or None,
                        ordre_preseance,
                        1 if actif else 0,
                        int(ref_id),
                    ),
                )

    def delete_medaille(self, ref_id: int) -> None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM ref_medaille WHERE id = %s", (int(ref_id),))

    def insert_decoration(
        self,
        *,
        code: str,
        libelle_court: str | None,
        libelle_long: str | None = None,
        categorie: str | None = None,
        ordre_preseance: int | None = None,
        actif: bool = True,
    ) -> int:
        c = (code or "").strip()
        if not c:
            raise ValueError("Le code décoration est obligatoire.")
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO ref_decoration (
                      code, libelle_court, libelle_long, categorie, ordre_preseance, actif
                    ) VALUES (%s, %s, %s, %s, %s, %s)
                    """,
                    (
                        c,
                        (libelle_court or "").strip() or None,
                        (libelle_long or "").strip() or None,
                        (categorie or "").strip() or None,
                        ordre_preseance,
                        1 if actif else 0,
                    ),
                )
                return int(cur.lastrowid)

    def update_decoration(
        self,
        ref_id: int,
        *,
        code: str,
        libelle_court: str | None,
        libelle_long: str | None = None,
        categorie: str | None = None,
        ordre_preseance: int | None = None,
        actif: bool = True,
    ) -> None:
        c = (code or "").strip()
        if not c:
            raise ValueError("Le code décoration est obligatoire.")
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE ref_decoration SET
                      code=%s, libelle_court=%s, libelle_long=%s,
                      categorie=%s, ordre_preseance=%s, actif=%s
                    WHERE id=%s
                    """,
                    (
                        c,
                        (libelle_court or "").strip() or None,
                        (libelle_long or "").strip() or None,
                        (categorie or "").strip() or None,
                        ordre_preseance,
                        1 if actif else 0,
                        int(ref_id),
                    ),
                )

    def delete_decoration(self, ref_id: int) -> None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM ref_decoration WHERE id = %s", (int(ref_id),))

    def count_attributions(self) -> int:
        if not self.table_ready():
            return 0
        with self._connect(read_only=True) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) FROM agent_distinction")
                row = cur.fetchone()
                return int(row[0] or 0) if row else 0

    def seed_defaults_if_empty(self) -> None:
        """Nomenclature congolaise de départ (tables vides), et retrait de l'ancienne liste française.

        L'ancienne version créait une liste française (Légion d'honneur…) : ces entrées
        sont retirées seulement si aucun agent ne les porte. La liste congolaise n'est
        insérée que si les deux tables sont alors vides : une entrée supprimée volontairement
        par l'utilisateur n'est jamais recréée.
        """
        from sme_gend.services.distinction_nomenclature import (
            CONGO_DECORATIONS, CONGO_MEDAILLES, LEGACY_FRENCH_SEED,
        )

        with self._connect() as conn:
            with conn.cursor() as cur:
                for table, column in (("ref_medaille", "ref_medaille_id"), ("ref_decoration", "ref_decoration_id")):
                    for code, court in LEGACY_FRENCH_SEED[table]:
                        cur.execute(
                            f"DELETE r FROM {table} r WHERE r.code = %s AND r.libelle_court = %s "
                            f"AND NOT EXISTS (SELECT 1 FROM agent_distinction d WHERE d.{column} = r.id)",
                            (code, court),
                        )
                cur.execute("SELECT (SELECT COUNT(*) FROM ref_medaille) + (SELECT COUNT(*) FROM ref_decoration)")
                if int((cur.fetchone() or (0,))[0]):
                    return
                for table, seed in (("ref_medaille", CONGO_MEDAILLES), ("ref_decoration", CONGO_DECORATIONS)):
                    for code, court, long_, cat, ordre in seed:
                        cur.execute(
                            f"""
                            INSERT INTO {table} (
                              code, libelle_court, libelle_long, categorie, ordre_preseance, actif
                            ) VALUES (%s, %s, %s, %s, %s, 1)
                            """,
                            (code, court, long_, cat, ordre),
                        )

    def attribution_counts(self) -> dict[tuple[str, int], int]:
        """{(type, id référentiel): nombre d'attributions} ; type = medaille / decoration."""
        if not self.table_ready():
            return {}
        with self._connect(read_only=True) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT 'medaille', ref_medaille_id, COUNT(*) FROM agent_distinction "
                    "WHERE ref_medaille_id IS NOT NULL GROUP BY ref_medaille_id "
                    "UNION ALL SELECT 'decoration', ref_decoration_id, COUNT(*) FROM agent_distinction "
                    "WHERE ref_decoration_id IS NOT NULL GROUP BY ref_decoration_id"
                )
                return {(str(k), int(i)): int(n) for k, i, n in cur.fetchall()}

    def list_all_attributions(self) -> list[tuple]:
        """Toutes les attributions : (id, N° agent, nom, type, id réf., libellé, grade/classe,
        date d'attribution, n° arrêté, date arrêté, catégorie)."""
        if not self.table_ready():
            return []
        with self._connect(read_only=True) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT d.id, a.legacy_access_id, a.noms,
                           CASE WHEN d.ref_medaille_id IS NOT NULL THEN 'medaille' ELSE 'decoration' END,
                           COALESCE(d.ref_medaille_id, d.ref_decoration_id),
                           COALESCE(rm.libelle_court, rm.code, rd.libelle_court, rd.code, ''),
                           d.grade_distinction, d.date_attribution, d.numero_arrete, d.date_arrete,
                           COALESCE(rm.categorie, rd.categorie)
                    FROM agent_distinction d
                    JOIN agent a ON a.id = d.agent_id
                    LEFT JOIN ref_medaille rm ON rm.id = d.ref_medaille_id
                    LEFT JOIN ref_decoration rd ON rd.id = d.ref_decoration_id
                    ORDER BY d.date_attribution IS NULL, d.date_attribution DESC, a.noms, d.id DESC
                    """
                )
                return list(cur.fetchall())
