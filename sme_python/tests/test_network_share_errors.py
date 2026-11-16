"""Dossier réseau des médias inaccessible : message clair, et le dossier de l'agent s'ouvre quand même."""
from pathlib import Path

from sme_gend.services import personnel_media
from sme_gend.services.mysql_health import format_mysql_error_for_user

SHARE = "\\\\192.168.0.8\\folder_sme\\AGENT_DATA"


def test_refused_credentials_are_explained_in_plain_french():
    text = format_mysql_error_for_user(OSError(None, "refus", SHARE, 1326))
    assert "dossier réseau partagé est inaccessible" in text
    assert "mot de passe Windows" in text and SHARE in text and "\\\\192.168.0.8 " in text
    assert "WinError" not in text and "\\\\\\\\" not in text


def test_local_file_errors_keep_their_usual_message():
    text = format_mysql_error_for_user(OSError(None, "refus", "C:\\temp\\x", 1326))
    assert "dossier réseau" not in text


def test_unreachable_media_root_is_skipped_instead_of_failing(monkeypatch):
    class _Unreachable(type(Path())):
        def is_dir(self):
            raise OSError(None, "refus", SHARE, 1326)

    monkeypatch.setattr(personnel_media, "personnel_media_root", lambda: _Unreachable(SHARE))
    monkeypatch.setattr(personnel_media, "_bundled_media_roots", lambda: [])
    monkeypatch.setattr(personnel_media, "_project_data_media_root", lambda: None)
    assert personnel_media._media_search_roots() == []
    assert personnel_media.person_photo_path("123") is None


def test_opening_a_dossier_does_not_fail_when_media_folders_cannot_be_created(monkeypatch):
    class _Unreachable(type(Path())):
        def mkdir(self, *a, **kw):
            raise OSError(None, "refus", SHARE, 1326)

    monkeypatch.setattr(personnel_media, "personnel_media_root", lambda: _Unreachable(SHARE))
    personnel_media.ensure_personnel_media_dirs()          # ne lève plus : la fiche s'ouvre sans photo


def test_application_reset_removes_photos_but_keeps_grade_insignia(monkeypatch, tmp_path):
    from sme_gend.services import application_reset_files as reset
    media = tmp_path / "media"
    (media / "photos").mkdir(parents=True)
    (media / "grades").mkdir()
    (media / "photos" / "23001.jpg").write_bytes(b"x")
    (media / "grades" / "general_de_brigade.png").write_bytes(b"x")
    monkeypatch.setattr("sme_gend.services.backup_restore_service._collect_personnel_media_roots",
                        lambda settings: [media])
    monkeypatch.setattr("sme_gend.services.sme_month_closure.sme_archives_dir", lambda: tmp_path / "archives")
    monkeypatch.setattr("sme_gend.config.settings.project_root", lambda: tmp_path)
    paths = reset.reset_local_paths(object(), keep_document_history=True)
    assert (media / "photos" / "23001.jpg").resolve() in paths
    assert not any("grades" in str(p) for p in paths)
