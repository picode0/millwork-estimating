"""Upload pipeline: store the file, split pages, score them for millwork."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import DocPage, Document, DocumentKind
from app.services import storage
from app.services.page_classifier import pick_with_sections, score_page
from app.services.pdf_pages import read_pages


class DuplicateDocument(ValueError):
    def __init__(self, existing: Document):
        super().__init__(f"Already uploaded as document {existing.id} ({existing.filename})")
        self.existing = existing


def ingest_pdf(
    session: Session, project_id: int, filename: str, content: bytes, kind: DocumentKind, revision: int = 0
) -> Document:
    key, digest = storage.save(content, project_id, filename)
    existing = session.scalar(select(Document).where(Document.project_id == project_id, Document.sha256 == digest))
    if existing:
        raise DuplicateDocument(existing)

    # Revision is set by the person uploading (0 = tender set, 1 = addendum 1 reissue, ...).
    # Phase 4 compares revisions of the same sheets to draft change orders.
    doc = Document(project_id=project_id, filename=filename, kind=kind, file_key=key, sha256=digest,
                   revision=revision)

    pages = read_pages(content)
    scores = [score_page(p.text, p.sheet_no) for p in pages]
    picks = pick_with_sections([p.text for p in pages], [s.score for s in scores])
    doc.page_count = len(pages)
    for p, s, picked in zip(pages, scores, picks):
        reasons = list(s.reasons)
        if not p.text_readable:
            reasons.append("text layer unreadable: check this page by eye or with vision")
        doc.pages.append(DocPage(
            page_no=p.page_no, sheet_no=p.sheet_no, text=p.text if p.text_readable else "",
            millwork_score=s.score, is_millwork=picked, score_reasons="; ".join(reasons) or None,
        ))
    session.add(doc)
    session.commit()
    return doc
