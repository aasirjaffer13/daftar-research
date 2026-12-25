"""Export the local DAFTAR library as a zip for a hosted instance.

Produces ``seed.zip`` containing a checkpointed ``daftar.db`` plus the uploaded
PDFs, which can be POSTed to a host's ``/api/v1/admin/seed`` endpoint:

    python scripts/export_seed.py --out seed.zip
    curl -X POST https://<host>/api/v1/admin/seed \\
         -H "X-Seed-Token: $TOKEN" \\
         -F "archive=@seed.zip"

The database is copied, not moved, so the local instance keeps working.
"""

from __future__ import annotations

import argparse
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
COUNTED = ("papers", "chunks", "embeddings", "extractions", "graph_edges")


def _table_counts(db_path: Path) -> dict[str, int]:
    conn = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
    try:
        names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        return {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in COUNTED if t in names}
    finally:
        conn.close()


def build_archive(db_path: Path, uploads_dir: Path, out_path: Path) -> dict[str, int]:
    """Checkpoint the WAL, copy the database, and bundle it with the uploads."""
    counts: dict[str, int] = {}
    with tempfile.TemporaryDirectory(prefix="daftar_export_") as tmp:
        staging = Path(tmp)
        copy_path = staging / "daftar.db"

        # Fold the WAL back into the main file so the copy is self-contained.
        src = sqlite3.connect(str(db_path))
        try:
            src.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        finally:
            src.close()

        shutil.copy2(db_path, copy_path)
        counts = _table_counts(copy_path)

        out_path.parent.mkdir(parents=True, exist_ok=True)
        with ZipFile(out_path, "w", ZIP_DEFLATED) as zf:
            zf.write(copy_path, "daftar.db")
            if uploads_dir.is_dir():
                for item in sorted(uploads_dir.rglob("*")):
                    if item.is_file():
                        zf.write(item, Path("uploads") / item.name)
    return counts


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default=str(BACKEND_DIR / "data" / "daftar.db"))
    parser.add_argument("--uploads", default=str(BACKEND_DIR / "data" / "uploads"))
    parser.add_argument("--out", default=str(REPO_ROOT / "seed.zip"))
    args = parser.parse_args()

    db_path = Path(args.db)
    if not db_path.is_file():
        print(f"error: no database at {db_path}", file=sys.stderr)
        return 1

    counts = build_archive(db_path, Path(args.uploads), Path(args.out))
    size_mb = Path(args.out).stat().st_size / (1024 * 1024)
    print(f"wrote {args.out} ({size_mb:.2f} MB)")
    for table, n in counts.items():
        print(f"  {table}: {n}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
