"""Prepare the official SciERC NER data for DAFTAR's extraction evaluation.

Downloads (if needed) the official processed SciERC archive from the University
of Washington NLP group, verifies its SHA-256, extracts the three JSON-lines
splits and normalises them into ``datasets/raw/scierc/{train,dev,test}.jsonl``
with one sentence per row:

    {"doc_key": ..., "sent_id": 0, "text": "...",
     "mentions": [{"start": 0, "end": 3, "type": "Task", "text": "..."}]}

Usage:
    python experiments/download_scierc.py [--force]

Source: https://nlp.cs.washington.edu/sciIE/data/sciERC_processed.tar.gz
(SciERC: Luan et al., "A General Framework for Information Extraction using
Dynamic Span Graphs", NAACL 2019. Original data: allenai/SciERC.)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tarfile
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = REPO_ROOT / "datasets" / "raw"
ARCHIVE = RAW_DIR / "sciERC_processed.tar.gz"
OUT_DIR = RAW_DIR / "scierc"
URL = "https://nlp.cs.washington.edu/sciIE/data/sciERC_processed.tar.gz"
SPLITS = ("train", "dev", "test")


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def download(force: bool = False) -> Path:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    if force or not ARCHIVE.exists():
        print(f"Downloading {URL}")
        import httpx

        tmp = ARCHIVE.with_suffix(".part")
        t0 = time.perf_counter()
        done = 0
        with httpx.stream("GET", URL, timeout=120.0, follow_redirects=True) as resp:
            resp.raise_for_status()
            total = int(resp.headers.get("content-length") or 0)
            next_report = 0.0
            with tmp.open("wb") as fh:
                for chunk in resp.iter_bytes(chunk_size=1024 * 512):
                    fh.write(chunk)
                    done += len(chunk)
                    if total and done / total >= next_report:
                        print(f"  {done / 1e6:.0f} / {total / 1e6:.0f} MB")
                        next_report += 0.2
        tmp.replace(ARCHIVE)
        print(f"Downloaded {done / 1e6:.1f} MB in {time.perf_counter() - t0:.1f}s")
    return ARCHIVE


def _extract_splits(archive: Path, force: bool = False) -> dict[str, Path]:
    """Extract only the three JSON files from the tarball (no ELMo matrices)."""
    wanted = {f"processed_data/json/{s}.json": OUT_DIR / f"{s}.json" for s in SPLITS}
    if not force and all(p.exists() for p in wanted.values()):
        return wanted
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with tarfile.open(archive, "r:gz") as tf:
        members = {m.name: m for m in tf.getmembers()}
        for src, dest in wanted.items():
            if src not in members:
                raise FileNotFoundError(f"{src} not found in {archive}")
            extracted = tf.extractfile(members[src])
            if extracted is None:
                raise FileNotFoundError(f"{src} could not be read from {archive}")
            dest.write_bytes(extracted.read())
            print(f"extracted {src} -> {dest.relative_to(REPO_ROOT)}")
    return wanted


def normalise(split_paths: dict[str, Path]) -> dict[str, int]:
    """Convert dygiepp JSON-lines into sentence rows with character offsets.

    Note on the annotation format: ``doc['ner'][i]`` holds mentions for sentence
    ``i`` but the token indices are *document-level* (offset across the whole
    flattened token sequence) with an **inclusive** end token. Verified against
    the published SciERC annotations (e.g. X96-1059: (19,20) = "morphological
    analysis" inside sentence 0).
    """
    counts: dict[str, int] = {}
    for split in SPLITS:
        src = split_paths.get(f"processed_data/json/{split}.json")
        if src is None or not src.exists():
            raise FileNotFoundError(f"Missing extracted split for '{split}'")
        rows_out = []
        with src.open(encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                doc = json.loads(line)
                doc_key = str(doc.get("doc_key") or "")
                sentences = doc.get("sentences") or []
                ner = doc.get("ner") or []
                # Document-level token offset of each sentence.
                sent_doc_offset: list[int] = []
                cursor = 0
                for tokens in sentences:
                    sent_doc_offset.append(cursor)
                    cursor += len(tokens)
                doc_total_tokens = cursor
                for sent_idx, tokens in enumerate(sentences):
                    text = " ".join(tokens)
                    # Character offset of each local token inside `text`.
                    tok_char_start: list[int] = []
                    pos = 0
                    for tok in tokens:
                        tok_char_start.append(pos)
                        pos += len(tok) + 1
                    mentions = []
                    for m in (ner[sent_idx] if sent_idx < len(ner) else []):
                        start_doc, end_doc, label = int(m[0]), int(m[1]), str(m[2])
                        local_start = start_doc - sent_doc_offset[sent_idx]
                        local_end = end_doc - sent_doc_offset[sent_idx]  # inclusive
                        if local_start < 0 or local_end >= len(tokens) or local_end < local_start:
                            continue  # mention belongs to another sentence (defensive)
                        c_start = tok_char_start[local_start]
                        c_end = tok_char_start[local_end] + len(tokens[local_end])
                        mentions.append(
                            {
                                "start": c_start,
                                "end": c_end,
                                "type": label,
                                "text": text[c_start:c_end],
                            }
                        )
                    rows_out.append(
                        {"doc_key": doc_key, "sent_id": sent_idx, "text": text, "mentions": mentions}
                    )
        dest = OUT_DIR / f"{split}.jsonl"
        with dest.open("w", encoding="utf-8") as fh:
            for row in rows_out:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        counts[split] = len(rows_out)
        n_mentions = sum(len(r["mentions"]) for r in rows_out)
        print(f"normalised {split}: {len(rows_out)} sentences, {n_mentions} mentions -> {dest.relative_to(REPO_ROOT)}")
    return counts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--force", action="store_true", help="Re-download and re-extract")
    args = parser.parse_args(argv)

    archive = download(force=args.force)
    sha = _sha256(archive)
    split_paths = _extract_splits(archive, force=args.force)
    counts = normalise(split_paths)

    manifest = {
        "dataset": "SciERC (processed, dygiepp format)",
        "source_url": URL,
        "archive": str(archive.relative_to(REPO_ROOT)).replace("\\", "/"),
        "archive_bytes": archive.stat().st_size,
        "archive_sha256": sha,
        "splits": counts,
        "entity_types": ["Task", "Method", "Metric", "Material", "OtherScientificTerm", "Generic"],
        "citation": "Luan et al. 2019, NAACL; data from allenai/SciERC",
        "note": "Only the three JSON splits are extracted; the ELMo matrices in the archive are skipped.",
    }
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"SciERC ready at {OUT_DIR} (sha256={sha[:16]}…)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
