"""Tests for the one-off library import endpoint (POST /admin/seed)."""

from __future__ import annotations

import io
import sqlite3
import tempfile
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import get_settings
from tests.conftest import SAMPLE_PAPERS, import_sample


def _export_zip(tmp_path: Path) -> bytes:
    """Build a seed archive shaped like scripts/export_seed.py output."""
    src_db = tmp_path / "source.db"
    conn = sqlite3.connect(str(src_db))
    conn.executescript(
        """
        CREATE TABLE papers (id INTEGER PRIMARY KEY, title TEXT NOT NULL, pdf_path TEXT);
        CREATE TABLE chunks (id INTEGER PRIMARY KEY, paper_id INTEGER, text TEXT);
        INSERT INTO papers VALUES (1, 'Imported Paper', NULL);
        INSERT INTO chunks VALUES (1, 1, 'chunk text');
        """
    )
    conn.commit()
    conn.close()

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.write(src_db, "daftar.db")
    return buf.getvalue()


def test_seed_requires_token(client: TestClient, tmp_path: Path) -> None:
    archive = _export_zip(tmp_path)

    assert client.post("/api/v1/admin/seed", files={"archive": ("seed.zip", archive, "application/zip")}).status_code == 422
    bad = client.post(
        "/api/v1/admin/seed",
        files={"archive": ("seed.zip", archive, "application/zip")},
        headers={"X-Seed-Token": "wrong"},
    )
    assert bad.status_code == 422


def test_seed_rejects_non_zip(client: TestClient) -> None:
    resp = client.post(
        "/api/v1/admin/seed",
        files={"archive": ("seed.zip", b"not a zip", "application/zip")},
        headers={"X-Seed-Token": "test-seed-token"},
    )
    assert resp.status_code == 422


def test_seed_imports_tables(client: TestClient, tmp_path: Path) -> None:
    assert client.get("/api/v1/meta").json()["counts"]["papers"] == 0
    archive = _export_zip(tmp_path)

    resp = client.post(
        "/api/v1/admin/seed",
        files={"archive": ("seed.zip", archive, "application/zip")},
        headers={"X-Seed-Token": "test-seed-token"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["copied"]["papers"]["written"] == 1
    assert body["copied"]["papers"]["filled"]
    assert body["totals"]["papers"] == 1


def test_seed_is_idempotent(client: TestClient, tmp_path: Path) -> None:
    archive = _export_zip(tmp_path)
    headers = {"X-Seed-Token": "test-seed-token"}
    first = client.post("/api/v1/admin/seed", files={"archive": ("seed.zip", archive, "application/zip")}, headers=headers)
    second = client.post("/api/v1/admin/seed", files={"archive": ("seed.zip", archive, "application/zip")}, headers=headers)
    assert first.status_code == 200 and second.status_code == 200
    assert second.json()["totals"]["papers"] == 1


def test_seed_hidden_without_token_configured(client: TestClient, monkeypatch) -> None:
    monkeypatch.setenv("DAFTAR_SEED_TOKEN", "")
    get_settings.cache_clear()
    try:
        resp = client.post(
            "/api/v1/admin/seed",
            files={"archive": ("seed.zip", b"any", "application/zip")},
            headers={"X-Seed-Token": "anything"},
        )
        assert resp.status_code == 404
    finally:
        monkeypatch.setenv("DAFTAR_SEED_TOKEN", "test-seed-token")
        get_settings.cache_clear()


def test_export_script_roundtrip(client: TestClient, tmp_path: Path) -> None:
    """The bundled export script must produce an archive the endpoint accepts."""
    import subprocess
    import sys

    import_sample(client, 0)
    assert client.get("/api/v1/papers").json()["total"] == 1

    db_path = Path(tempfile.gettempdir()) / "daftar_export_test" / "export.db"
    db_path.parent.mkdir(parents=True, exist_ok=True)

    # Copy the live test DB out to a throwaway location so the test can export it.
    live = Path(str(get_settings().database_url).removeprefix("sqlite:///"))
    conn = sqlite3.connect(str(live))
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    conn.close()
    db_path.write_bytes(live.read_bytes())

    out = tmp_path / "seed.zip"
    repo_root = Path(__file__).resolve().parents[2]
    result = subprocess.run(
        [
            sys.executable,
            str(repo_root / "scripts" / "export_seed.py"),
            "--db",
            str(db_path),
            "--uploads",
            str(tmp_path / "uploads"),
            "--out",
            str(out),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert out.is_file()

    resp = client.post(
        "/api/v1/admin/seed",
        files={"archive": ("seed.zip", out.read_bytes(), "application/zip")},
        headers={"X-Seed-Token": "test-seed-token"},
    )
    assert resp.status_code == 200
    assert resp.json()["totals"]["papers"] == 1


def test_sample_papers_constant_unchanged() -> None:
    assert SAMPLE_PAPERS[0]["doi"] == "10.1000/test.1"
