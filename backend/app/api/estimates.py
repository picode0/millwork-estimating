from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import get_session
from app.models import DocPage, Document, Estimate, EstimateLine, LineKind, Project
from app.schemas import (
    EstimateIn, EstimateLineIn, EstimateLineOut, EstimateLinePatch, EstimateOut, ExtractionResult, TotalsOut,
)
from app.services import storage
from app.services.extraction import ExtractionError, draft_takeoff, to_decimal
from app.services.pdf_pages import extract_pages
from app.services.pricing import PricedLine, compute_totals

router = APIRouter(tags=["estimates"])

MAX_PAGES_PER_CALL = 20


def _line_out(line: EstimateLine) -> EstimateLineOut:
    out = EstimateLineOut.model_validate(line, from_attributes=True)
    out.extended = PricedLine(line.kind, line.quantity, line.unit_cost, line.waste_pct or Decimal(0)).extended.quantize(
        Decimal("0.01"))
    return out


def _estimate_out(est: Estimate) -> EstimateOut:
    t = compute_totals(
        [PricedLine(l.kind, l.quantity, l.unit_cost, l.waste_pct or Decimal(0)) for l in est.lines],
        est.overhead_mode, est.overhead_value, est.profit_mode, est.profit_value, est.discount,
    )
    totals = TotalsOut(**{k: getattr(t, k) for k in TotalsOut.model_fields if hasattr(t, k)},
                       unreviewed_lines=sum(1 for l in est.lines if not l.reviewed))
    return EstimateOut(
        **{k: getattr(est, k) for k in EstimateIn.model_fields},
        id=est.id, project_id=est.project_id, version=est.version, status=est.status,
        lines=[_line_out(l) for l in est.lines], totals=totals,
    )


def _get_estimate(session: Session, estimate_id: int) -> Estimate:
    est = session.get(Estimate, estimate_id)
    if not est:
        raise HTTPException(404, "Estimate not found")
    return est


@router.post("/projects/{project_id}/estimates", response_model=EstimateOut, status_code=201)
def create_estimate(project_id: int, body: EstimateIn, session: Session = Depends(get_session)):
    if not session.get(Project, project_id):
        raise HTTPException(404, "Project not found")
    version = (session.scalar(select(func.max(Estimate.version)).where(Estimate.project_id == project_id)) or 0) + 1
    est = Estimate(project_id=project_id, version=version, **body.model_dump())
    session.add(est)
    session.commit()
    return _estimate_out(est)


@router.get("/estimates/{estimate_id}", response_model=EstimateOut)
def get_estimate(estimate_id: int, session: Session = Depends(get_session)):
    return _estimate_out(_get_estimate(session, estimate_id))


@router.patch("/estimates/{estimate_id}", response_model=EstimateOut)
def update_estimate(estimate_id: int, body: EstimateIn, session: Session = Depends(get_session)):
    """Change markups, margin or discount; totals recalculate."""
    est = _get_estimate(session, estimate_id)
    for k, v in body.model_dump().items():
        setattr(est, k, v)
    session.commit()
    return _estimate_out(est)


@router.post("/estimates/{estimate_id}/lines", response_model=EstimateLineOut, status_code=201)
def add_line(estimate_id: int, body: EstimateLineIn, session: Session = Depends(get_session)):
    est = _get_estimate(session, estimate_id)
    line = EstimateLine(estimate_id=est.id, **body.model_dump())
    session.add(line)
    session.commit()
    return _line_out(line)


@router.patch("/lines/{line_id}", response_model=EstimateLineOut)
def update_line(line_id: int, body: EstimateLinePatch, session: Session = Depends(get_session)):
    line = session.get(EstimateLine, line_id)
    if not line:
        raise HTTPException(404, "Line not found")
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(line, k, v)
    session.commit()
    return _line_out(line)


@router.delete("/lines/{line_id}", status_code=204)
def delete_line(line_id: int, session: Session = Depends(get_session)):
    line = session.get(EstimateLine, line_id)
    if line:
        session.delete(line)
        session.commit()


@router.post("/estimates/{estimate_id}/draft-from-documents", response_model=ExtractionResult)
def draft_from_documents(estimate_id: int, session: Session = Depends(get_session)):
    """Send the project's selected millwork pages to Claude and add its lines as
    unreviewed drafts. Costs API credits: run it once per document set."""
    est = _get_estimate(session, estimate_id)
    docs = session.scalars(select(Document).where(Document.project_id == est.project_id)).all()
    added, finishes, questions = 0, [], []
    for doc in docs:
        pages = [p for p in doc.pages if (p.user_override if p.user_override is not None else p.is_millwork)]
        if not pages:
            continue
        pdf = storage.load(doc.file_key)
        for start in range(0, len(pages), MAX_PAGES_PER_CALL):
            batch = pages[start:start + MAX_PAGES_PER_CALL]
            labels = [f"{doc.filename} page {p.page_no}" + (f", sheet {p.sheet_no}" if p.sheet_no else "") for p in batch]
            try:
                draft = draft_takeoff(extract_pages(pdf, [p.page_no for p in batch]), labels)
            except ExtractionError as e:
                raise HTTPException(502, str(e))
            for d in draft.lines:
                src: DocPage | None = batch[d.source_page - 1] if 1 <= d.source_page <= len(batch) else None
                session.add(EstimateLine(
                    estimate_id=est.id,
                    kind=LineKind(d.kind),
                    area=d.area, finish_code=d.finish_code, description=d.description,
                    quantity=to_decimal(d.quantity), unit=d.unit,
                    source_page_id=src.id if src else None, source_ref=d.source_sheet,
                    confidence=d.confidence, drafted_by_ai=True, reviewed=False,
                    notes=f"[{d.category}] {d.notes or ''}".strip(),
                ))
                added += 1
            finishes += draft.finishes
            questions += draft.questions
    session.commit()
    return ExtractionResult(lines_added=added, finishes=finishes, questions=questions)
