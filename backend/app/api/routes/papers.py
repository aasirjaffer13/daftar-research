"""Paper library routes: CRUD, imports, external search, reprocessing and collections."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError, ValidationError
from app.core.logging import get_logger
from app.db.session import get_db
from app.schemas.paper import (
    ArxivImportRequest,
    BatchImportRequest,
    CollectionCreate,
    CollectionDetail,
    CollectionOut,
    DoiImportRequest,
    ImportResult,
    PaperDetail,
    PaperListResponse,
    PaperUpdate,
    TextImportRequest,
    UrlImportRequest,
)
from app.services import ingestion
from app.services import papers as papers_service

logger = get_logger(__name__)
router = APIRouter(tags=["papers"])


# ── Collections (registered before /papers/{paper_id} style paths in their own router file) ──


@router.get("/papers", response_model=PaperListResponse)
def list_papers(
    q: str | None = Query(default=None, description="Search title, abstract, venue and authors"),
    year_from: int | None = None,
    year_to: int | None = None,
    topic: str | None = None,
    venue: str | None = None,
    author: str | None = None,
    source: str | None = None,
    has_fulltext: bool | None = None,
    collection_id: int | None = None,
    sort: Literal["newest", "oldest", "year_desc", "year_asc", "title", "citations"] = "newest",
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return papers_service.list_papers(
        db,
        query=q,
        year_from=year_from,
        year_to=year_to,
        topic=topic,
        venue=venue,
        author=author,
        source=source,
        has_fulltext=has_fulltext,
        collection_id=collection_id,
        sort=sort,
        page=page,
        page_size=page_size,
    )


@router.get("/papers/external/search")
def external_search(
    q: str = Query(min_length=2, max_length=300),
    source: Literal["openalex", "arxiv"] = "openalex",
    limit: int = Query(default=10, ge=1, le=20),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    results = ingestion.search_external(db, q, source=source, limit=limit)
    return {
        "query": q,
        "source": source,
        "count": len(results),
        "results": results,
        "notes": [] if results else ["No external results were returned (the upstream API may be unavailable or rate-limited)."],
    }


@router.post("/papers/upload", response_model=ImportResult)
async def upload_pdf(
    file: UploadFile = File(...),
    collection_id: int | None = Form(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from app.core.config import get_settings

    settings = get_settings()
    filename = file.filename or "upload.pdf"
    if not filename.lower().endswith(".pdf") and (file.content_type or "") not in {"application/pdf", "application/octet-stream"}:
        raise ValidationError("Only PDF files can be uploaded. Expected a .pdf file.")
    chunks: list[bytes] = []
    size = 0
    while True:
        part = await file.read(1024 * 1024)
        if not part:
            break
        size += len(part)
        if size > settings.max_upload_bytes:
            raise ValidationError(f"File exceeds the {settings.max_upload_mb:g} MB upload limit.")
        chunks.append(part)
    data = b"".join(chunks)
    if not data.startswith(b"%PDF-"):
        raise ValidationError("The uploaded file is not a valid PDF (missing %PDF header).")
    if collection_id is not None and db.get(__import__("app.db.models", fromlist=["Collection"]).Collection, collection_id) is None:
        raise NotFoundError(f"Collection {collection_id} not found.")
    return ingestion.import_pdf_bytes(db, data, filename=filename, source="pdf_upload", collection_id=collection_id)


@router.post("/papers/import/doi", response_model=ImportResult)
def import_doi(payload: DoiImportRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    return ingestion.import_doi(db, payload.doi, download_pdf=payload.download_pdf, collection_id=payload.collection_id)


@router.post("/papers/import/arxiv", response_model=ImportResult)
def import_arxiv(payload: ArxivImportRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    return ingestion.import_arxiv(db, payload.arxiv_id, download_pdf=payload.download_pdf, collection_id=payload.collection_id)


@router.post("/papers/import/url", response_model=ImportResult)
def import_url(payload: UrlImportRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    return ingestion.import_url(db, payload.url, collection_id=payload.collection_id)


@router.post("/papers/import/text", response_model=ImportResult)
def import_text(payload: TextImportRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    return ingestion.import_text(db, payload)


@router.post("/papers/import/batch")
def import_batch(payload: BatchImportRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    from app.core.config import get_settings

    limit = get_settings().max_import_batch
    if len(payload.dois) + len(payload.arxiv_ids) > limit:
        raise ValidationError(f"Batch imports are limited to {limit} identifiers per request.")
    if not payload.dois and not payload.arxiv_ids:
        raise ValidationError("Provide at least one DOI or arXiv identifier.")
    results: list[dict[str, Any]] = []
    for doi in payload.dois:
        try:
            res = ingestion.import_doi(db, doi, collection_id=payload.collection_id)
        except Exception as exc:  # keep the batch going; report per item
            db.rollback()
            res = {"status": "failed", "paper_id": None, "title": None, "message": str(exc), "warnings": []}
        res["identifier"] = doi
        res["kind"] = "doi"
        results.append(res)
    for aid in payload.arxiv_ids:
        try:
            res = ingestion.import_arxiv(db, aid, download_pdf=True, collection_id=payload.collection_id)
        except Exception as exc:
            db.rollback()
            res = {"status": "failed", "paper_id": None, "title": None, "message": str(exc), "warnings": []}
        res["identifier"] = aid
        res["kind"] = "arxiv"
        results.append(res)
    counts = {"imported": 0, "duplicate": 0, "failed": 0}
    for r in results:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    return {"counts": counts, "results": results}


@router.get("/papers/{paper_id}", response_model=PaperDetail)
def get_paper(paper_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    return papers_service.get_paper_detail(db, paper_id)


@router.patch("/papers/{paper_id}", response_model=PaperDetail)
def patch_paper(paper_id: int, payload: PaperUpdate, db: Session = Depends(get_db)) -> dict[str, Any]:
    detail = papers_service.update_paper(db, paper_id, payload)
    from app.db.models import Paper
    from app.graph.builder import refresh_paper_labels

    paper = db.get(Paper, paper_id)
    if paper is not None:
        refresh_paper_labels(db, {paper_id: paper.title})
        db.commit()
    return detail


@router.delete("/papers/{paper_id}")
def delete_paper(paper_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    ingestion.delete_paper(db, paper_id)
    return {"deleted": True, "paper_id": paper_id}


@router.post("/papers/{paper_id}/reprocess")
def reprocess_paper(paper_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    stats = ingestion.reprocess_paper(db, paper_id)
    return {"paper_id": paper_id, "message": "Paper reprocessed.", **stats}


@router.get("/papers/{paper_id}/pdf")
def get_paper_pdf(paper_id: int, db: Session = Depends(get_db)) -> FileResponse:
    from app.db.models import Paper

    paper = db.get(Paper, paper_id)
    if paper is None:
        raise NotFoundError(f"Paper {paper_id} not found.")
    path = ingestion._paper_pdf_path(paper)  # noqa: SLF001 - shared storage helper
    if path is None:
        raise NotFoundError("No stored PDF is available for this paper.")
    return FileResponse(path, media_type="application/pdf", filename=f"daftar-paper-{paper_id}.pdf")


# ── Collections ─────────────────────────────────────────────────────────────


@router.get("/collections", response_model=list[CollectionOut])
def list_collections(db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    return papers_service.list_collections(db)


@router.post("/collections", response_model=CollectionDetail, status_code=201)
def create_collection(payload: CollectionCreate, db: Session = Depends(get_db)) -> dict[str, Any]:
    from app.db.models import Collection, CollectionPaper, Paper

    name = " ".join(payload.name.split())
    if db.query(Collection).filter(Collection.name.ilike(name)).first() is not None:
        raise ValidationError(f"A collection named '{name}' already exists.")
    col = Collection(name=name, description=(payload.description or None))
    db.add(col)
    db.flush()
    valid_ids = [pid for pid in dict.fromkeys(payload.paper_ids) if db.get(Paper, pid) is not None]
    for pid in valid_ids:
        db.add(CollectionPaper(collection_id=col.id, paper_id=pid))
    db.commit()
    return papers_service.get_collection_detail(db, col.id)


@router.get("/collections/{collection_id}", response_model=CollectionDetail)
def get_collection(collection_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    return papers_service.get_collection_detail(db, collection_id)


@router.delete("/collections/{collection_id}")
def delete_collection(collection_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    from app.db.models import Collection

    col = db.get(Collection, collection_id)
    if col is None:
        raise NotFoundError(f"Collection {collection_id} not found.")
    db.delete(col)
    db.commit()
    return {"deleted": True, "collection_id": collection_id}


class CollectionPapersRequest(BaseModel):
    paper_ids: list[int] = Field(min_length=1, max_length=200)


@router.post("/collections/{collection_id}/papers", response_model=CollectionDetail)
def add_collection_papers(collection_id: int, payload: CollectionPapersRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    from app.db.models import Collection, CollectionPaper, Paper

    col = db.get(Collection, collection_id)
    if col is None:
        raise NotFoundError(f"Collection {collection_id} not found.")
    for pid in dict.fromkeys(payload.paper_ids):
        if db.get(Paper, pid) is None:
            continue
        exists = (
            db.query(CollectionPaper)
            .filter(CollectionPaper.collection_id == collection_id, CollectionPaper.paper_id == pid)
            .first()
        )
        if exists is None:
            db.add(CollectionPaper(collection_id=collection_id, paper_id=pid))
    db.commit()
    return papers_service.get_collection_detail(db, collection_id)


@router.delete("/collections/{collection_id}/papers/{paper_id}", response_model=CollectionDetail)
def remove_collection_paper(collection_id: int, paper_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    from app.db.models import Collection, CollectionPaper

    if db.get(Collection, collection_id) is None:
        raise NotFoundError(f"Collection {collection_id} not found.")
    db.query(CollectionPaper).filter(
        CollectionPaper.collection_id == collection_id, CollectionPaper.paper_id == paper_id
    ).delete(synchronize_session=False)
    db.commit()
    return papers_service.get_collection_detail(db, collection_id)
