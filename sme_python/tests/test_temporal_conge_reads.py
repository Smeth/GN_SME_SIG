from datetime import date

from sme_gend.repositories import temporal_reads


def test_monthly_conge_load_includes_expired_leave_when_padmin_stays_on_leave(monkeypatch):
    month = "2026-03"
    overdue_row = (
        "42",
        "ADMIN",
        date(2026, 1, 1),
        date(2026, 2, 20),
        51,
        None,
        "2026-01",
        "saisie",
        7,
        None,  # lieu (facultatif)
    )
    executions = []

    class Cursor:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def execute(self, query, params):
            executions.append((query, params))

        def fetchall(self):
            return [] if len(executions) == 1 else [overdue_row]

    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def cursor(self):
            return Cursor()

    class Repository:
        _settings = object()

        def _connect(self, *, read_only):
            assert read_only
            return Connection()

    monkeypatch.setattr(temporal_reads, "eligibility", lambda *args, **kwargs: ("1=1", ()))
    monkeypatch.setattr(
        "sme_gend.services.membership_scope.visible_agent_clause",
        lambda *args, **kwargs: ("", ()),
    )
    monkeypatch.setattr(
        "sme_gend.config.liste_generale_scope.resolve_export_mois",
        lambda _settings: month,
    )

    conges = temporal_reads.load_details(Repository(), "conge")

    assert conges["42"].date_fin == "2026-02-20"
    overdue_query, params = executions[1]
    assert "c.position_admin_libelle" in overdue_query
    assert params[0] == date(2026, 3, 1)
