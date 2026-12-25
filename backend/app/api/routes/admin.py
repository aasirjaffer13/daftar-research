"""One-off library import endpoint (used to move a local library into a hosted instance).

Cloud hosts get an empty database because ``backend/data/`` is gitignored, so an
operator can POST a zip produced by ``scripts/export_seed.py`` here and have the
papers, chunks, embeddings, extractions and graph edges copied in.

Disabled unless ``DAFTAR_SEED_TOKEN`` is set, and every request must present that
token. It is safe to leave deployed: with no token configured the route 404s.
"""

from __future__ import annotations

import io
import shutil
import sqlite3
import zipfile
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, Form, Header, UploadFile
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import NotFoundError, ValidationError
from app.core.logging import get_logger
from app.db.session import get_db

logger = get_logger(__name__)
router = APIRouter(tags=["admin"])

# Parents before children so foreign keys always resolve.
_TABLES = (
    "papers",
    "authors",
    "paper_authors",
    "topics",
    "paper_topics",
    "sections",
    "chunks",
    "embeddings",
    "extractions",
    "graph_edges",
    "citations",
    "external_citations",
    "collections",
    "collection_papers",
    "conversations",
    "messages",
)
_MAX_SEED_BYTES = 200 * 1024 * 1024


def _require_token(token: str | None, authorization: str | None) -> None:
    expected = get_settings().seed_token
    if not expected:
        # Hide the route entirely rather than advertising an unconfigured importer.
        raise NotFoundError("Not found")
    supplied = token or ((authorization or "").removeprefix("Bearer ").strip())
    if not supplied or supplied != expected:
        raise ValidationError("A valid seed token is required")


def _insert_statement(table: str, src_cols: set[str], dst_info: list[tuple]) -> tuple[str, list[str]]:
    """Build an INSERT that tolerates NOT NULL columns absent from the source.

    SQLAlchemy declares ``source``/``parse_status``/``has_fulltext`` as NOT NULL
    with *Python-side* defaults, which SQLite never stores as DDL defaults. A
    seed archive from an older schema (or a partial export) would therefore hit
    a NOT NULL violation. ``INSERT OR IGNORE`` hides that as a silent zero-row
    import, so the missing columns are filled explicitly here instead.
    """
    cols: list[str] = []
    exprs: list[str] = []
    filled: list[str] = []
    for _cid, name, ctype, notnull, dflt, _pk in dst_info:
        if name in src_cols:
            cols.append(name)
            exprs.append("?")
            continue
        if not notnull:
            continue  # nullable and absent: let the destination use NULL
        if dflt is not None:
            cols.append(name)
            exprs.append(str(dflt))
        else:
            cols.append(name)
            exprs.append(_default_expr(ctype))
        filled.append(name)
    stmt = f"INSERT OR IGNORE INTO {table} ({', '.join(cols)}) VALUES ({', '.join(exprs)})"
    return stmt, filled


def _default_expr(ctype: str) -> str:
    """Type-appropriate literal for a NOT NULL column with no declared default."""
    t = (ctype or "").upper()
    if "INT" in t or "BOOL" in t:
        return "0"
    if "REAL" in t or "FLOA" in t or "DOUB" in t or "NUMERIC" in t:
        return "0.0"
    if "DATE" in t or "TIME" in t:
        return "CURRENT_TIMESTAMP"
    return "''"


def _copy_tables(src: sqlite3.Connection, dst: sqlite3.Connection) -> dict[str, Any]:
    copied: dict[str, Any] = {}
    existing = {r[0] for r in dst.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    dst.execute("PRAGMA defer_foreign_keys=ON")
    for table in _TABLES:
        if table not in existing:
            continue
        dst_info = dst.execute(f"PRAGMA table_info({table})").fetchall()
        src_cols = {r[1] for r in src.execute(f"PRAGMA table_info({table})")}
        shared = [c for c in (r[1] for r in dst_info) if c in src_cols]
        if not shared:
            continue
        rows = src.execute(f"SELECT {', '.join(shared)} FROM {table}").fetchall()
        if not rows:
            continue
        stmt, filled = _insert_statement(table, src_cols, dst_info)
        before = dst.total_changes
        dst.executemany(stmt, rows)
        written = dst.total_changes - before
        copied[table] = {"read": len(rows), "written": written, "filled": filled}
        if written < len(rows):
            # Not fatal (duplicates are expected on re-import), but never silent.
            copied[table]["skipped"] = len(rows) - written
    dst.commit()
    return copied


@router.post("/admin/seed")
def seed_library(
    archive: UploadFile = File(..., description="Zip from scripts/export_seed.py"),
    token: str | None = Form(default=None),
    x_seed_token: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Merge an exported library into the live database. Idempotent (INSERT OR IGNORE)."""
    _require_token(token or x_seed_token, authorization)
    settings = get_settings()
    settings.ensure_dirs()

    payload = archive.file.read(_MAX_SEED_BYTES + 1)
    if len(payload) > _MAX_SEED_BYTES:
        raise ValidationError(f"Archive larger than {_MAX_SEED_BYTES // (1024 * 1024)} MB")

    staging = settings.data_dir / "_seed_tmp"
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True, exist_ok=True)

    try:
        with zipfile.ZipFile(io.BytesIO(payload)) as zf:
            names = zf.namelist()
            if "daftar.db" not in names:
                raise ValidationError("Archive is missing daftar.db")
            zf.extractall(staging)  # noqa: S202 - archive is operator-supplied and token-gated
    except zipfile.BadZipFile as exc:
        raise ValidationError("Archive is not a valid zip file") from exc

    src_path = staging / "daftar.db"
    local_db = Path(str(settings.database_url).removeprefix("sqlite:///").removeprefix("sqlite://"))
    if not str(settings.database_url).startswith("sqlite"):
        raise ValidationError("Seed import currently supports SQLite targets only")
    if not local_db.is_absolute():
        local_db = (Path.cwd() / local_db).resolve()

    uploads = 0
    for extracted in (staging / "uploads").rglob("*"):
        if extracted.is_file():
            shutil.copy2(extracted, settings.upload_dir / extracted.name)
            uploads += 1

    src = sqlite3.connect(str(src_path))
    dst = sqlite3.connect(str(local_db))
    try:
        counts = _copy_tables(src, dst)
        # Relocate stored PDFs: the exporter's absolute paths do not exist here.
        for paper_id, original in src.execute(
            "SELECT id, pdf_path FROM papers WHERE pdf_path IS NOT NULL"
        ).fetchall():
            target = settings.upload_dir / Path(original).name
            dst.execute(
                "UPDATE papers SET pdf_path = ? WHERE id = ?",
                (str(target) if target.exists() else None, paper_id),
            )
        dst.commit()
        totals = {
            t: dst.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
            for t in ("papers", "chunks", "embeddings")
        }
    finally:
        src.close()
        dst.close()
        shutil.rmtree(staging, ignore_errors=True)

    logger.info("Seeded library from archive: %s", counts)
    return {"copied": counts, "uploads": uploads, "totals": totals}
