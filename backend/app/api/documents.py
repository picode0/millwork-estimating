from fastapi import APIRouter, Depends, Form, HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_session
from app.models import DocPage, Document, DocumentKind, Project
from app.schemas import DocPageOut, DocumentOut, PageOverride
from app.services.ingest import DuplicateDocument, ingest_pdf

router = APIRouter(tags=["documents"])


def _out(doc: Document) -> DocumentOut:
    out = DocumentOut.model_validate(doc)
    out.millwork_pages = [p.page_no for p in doc.pages if _selected(p)]
    return out


def _selected(page: DocPage) -> bool:
    return page.user_override if page.user_override is not None else page.is_millwork


@router.post("/projects/{project_id}/documents", response_model=DocumentOut, status_code=201)
async def upload_document(
    project_id: int,
    file: UploadFile,
    kind: DocumentKind = Form(DocumentKind.DRAWINGS),
    revision: int = Form(0),
    session: Session = Depends(get_session),
):
    """Upload a PDF (drawings, spec book, addendum...). Pages are split and scored
    for millwork right away; check the picks with GET .../pages."""
    if not session.get(Project, project_id):
        raise HTTPException(404, "Project not found")
    if not (file.filename or "").lower().endswith(".pdf"):
        raise HTTPException(415, "Only PDF files are supported for now")
    try:
        doc = ingest_pdf(session, project_id, file.filename or "upload.pdf", await file.read(), kind, revision)
    except DuplicateDocument as e:
        raise HTTPException(409, str(e))
    return _out(doc)


@router.get("/projects/{project_id}/documents", response_model=list[DocumentOut])
def list_documents(project_id: int, session: Session = Depends(get_session)):
    docs = session.scalars(select(Document).where(Document.project_id == project_id).order_by(Document.id))
    return [_out(d) for d in docs]


@router.get("/documents/{document_id}/pages", response_model=list[DocPageOut])
def list_pages(document_id: int, millwork_only: bool = False, session: Session = Depends(get_session)):
    doc = session.get(Document, document_id)
    if not doc:
        raise HTTPException(404, "Document not found")
    return [p for p in doc.pages if not millwork_only or _selected(p)]


@router.patch("/pages/{page_id}", response_model=DocPageOut)
def override_page(page_id: int, body: PageOverride, session: Session = Depends(get_session)):
    """The estimator includes or excludes a page; their choice beats the score."""
    page = session.get(DocPage, page_id)
    if not page:
        raise HTTPException(404, "Page not found")
    page.user_override = body.is_millwork
    session.commit()
    return page
