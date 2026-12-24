"""Download and extract the BEIR SciFact dataset into ``datasets/raw/scifact``.

Usage:
    python experiments/download_scifact.py [--force]

The dataset (Thakur et al., 2021; Wadden et al., 2020) is public:
https://public.ukp.informatik.tu-darmstadt.de/thakur/BEIR/datasets/scifact.zip

The script records the SHA-256 of the downloaded archive in ``manifest.json`` so
experiment results can be traced back to the exact data snapshot.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import zipfile
from pathlib import Path

import httpx

REPO_ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = REPO_ROOT / "datasets" / "raw"
DATASET_DIR = RAW_DIR / "scifact"
ZIP_PATH = RAW_DIR / "scifact.zip"
URL = "https://public.ukp.informatik.tu-darmstadt.de/thakur/BEIR/datasets/scifact.zip"


def _safe_extract(zip_path: Path, target: Path) -> None:
    target.mkdir(parents=True, exist_ok=True)
    root = target.resolve()
    with zipfile.ZipFile(zip_path) as zf:
        for member in zf.namelist():
            dest = (target / member).resolve()
            if not str(dest).startswith(str(root)):
                raise RuntimeError(f"Unsafe path in archive: {member}")
        zf.extractall(target)


def download(force: bool = False) -> Path:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    if force or not ZIP_PATH.exists():
        print(f"Downloading {URL}")
        tmp = ZIP_PATH.with_suffix(".zip.part")
        with httpx.stream("GET", URL, timeout=120.0, follow_redirects=True) as resp:
            resp.raise_for_status()
            total = int(resp.headers.get("content-length") or 0)
            done = 0
            next_report = 0.0
            with tmp.open("wb") as fh:
                for chunk in resp.iter_bytes(chunk_size=1024 * 256):
                    fh.write(chunk)
                    done += len(chunk)
                    if total and done / total >= next_report:
                        print(f"  {done / 1e6:.1f} / {total / 1e6:.1f} MB")
                        next_report += 0.25
        tmp.replace(ZIP_PATH)
    sha = hashlib.sha256(ZIP_PATH.read_bytes()).hexdigest()
    if force or not (DATASET_DIR / "corpus.jsonl").exists():
        _safe_extract(ZIP_PATH, RAW_DIR)
    manifest = {
        "dataset": "BEIR SciFact",
        "source_url": URL,
        "archive": str(ZIP_PATH.relative_to(REPO_ROOT)).replace("\\", "/"),
        "archive_bytes": ZIP_PATH.stat().st_size,
        "archive_sha256": sha,
        "extracted_to": str(DATASET_DIR.relative_to(REPO_ROOT)).replace("\\", "/"),
    }
    (DATASET_DIR / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"SciFact ready at {DATASET_DIR} (sha256={sha[:16]}…)")
    return DATASET_DIR


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--force", action="store_true", help="Re-download and re-extract even if present")
    args = parser.parse_args(argv)
    download(force=args.force)
    return 0


if __name__ == "__main__":
    sys.exit(main())
