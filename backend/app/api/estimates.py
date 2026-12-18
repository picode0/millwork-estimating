from decimal import Decimal

from collections import defaultdict

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import get_session
from app.models import DocPage, Document, Estimate, EstimateLine, LineKind, Project
from app.config import settings
from app.schemas import (
    EstimateIn, EstimateLineIn, EstimateLineOut, EstimateLinePatch, EstimateOut, ExtractionResult,
    FinishCheckOut, FinishIssueOut, TotalsOut,
)
from app.services import finish_check, storage
from app.services.bid_pdf import BidArea, BidData, render_pdf, split_items
from app.services.cabinets import expand
from app.services.extraction import ExtractionError, draft_takeoff, to_decimal
from app.services.pdf_pages import extract_pages
from app.services.pricing import PricedLine, compute_totals, price_alternates
from app.services.rules import Rules

router = APIRouter(tags=["estimates"])

MAX_PAGES_PER_CALL = 20


def _line_out(line: EstimateLine) -> EstimateLineOut:
    out = EstimateLineOut.model_validate(line, from_attributes=True)
    out.extended = PricedLine(line.kind, line.quantity, line.unit_cost, line.waste_pct or Decimal(0)).extended.quantize(
        Decimal("0.01"))
    return out


def _priced(line: EstimateLine) -> PricedLine:
    return PricedLine(line.kind, line.quantity, line.unit_cost, line.waste_pct or Decimal(0))


def _totals(est: Estimate):
    """Base bid totals (alternates left out) and the price of each alternate."""
    base = [_priced(l) for l in est.lines if not l.alternate]
    t = compute_totals(base, est.overhead_mode, est.overhead_value, est.profit_mode, est.profit_value, est.discount)
    groups: dict[str, list[PricedLine]] = defaultdict(list)
    for l in est.lines:
        if l.alternate:
            groups[l.alternate].append(_priced(l))
    alts = price_alternates(groups, est.overhead_mode, est.overhead_value, est.profit_mode, est.profit_value)
    return t, alts


def _estimate_out(est: Estimate) -> EstimateOut:
    t, alts = _totals(est)
    totals = TotalsOut(**{k: getattr(t, k) for k in TotalsOut.model_fields if hasattr(t, k)},
                       unreviewed_lines=sum(1 for l in est.lines if not l.reviewed), alternates=alts)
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
            rules = Rules.load()
            for c in expand(draft.cabinets, draft.supports, rules):
                session.add(EstimateLine(
                    estimate_id=est.id, kind=LineKind.MATERIAL, area=c.area, finish_code=c.finish_code,
                    description=c.description, quantity=c.quantity, unit=c.unit, waste_pct=c.waste_pct,
                    source_ref=c.source_sheet, confidence=c.confidence, drafted_by_ai=True, reviewed=False,
                    notes=f"[{c.category}, from cabinet list] {c.notes}",
                ))
                added += 1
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


def _project_legend(session: Session, project_id: int) -> dict[str, str]:
    legend: dict[str, str] = {}
    docs = session.scalars(select(Document).where(Document.project_id == project_id)).all()
    for doc in docs:
        for p in doc.pages:
            for code, text in finish_check.parse_legend(p.text or "").items():
                legend.setdefault(code, text)
    return legend


@router.get("/estimates/{estimate_id}/finish-check", response_model=FinishCheckOut)
def check_finishes(estimate_id: int, session: Session = Depends(get_session)):
    """Lines whose finish code isn't in the drawings' legend, or that name a different product.
    Fix the line, or move it to an alternate so the bid declares it."""
    est = _get_estimate(session, estimate_id)
    legend = _project_legend(session, est.project_id)
    issues = finish_check.check(
        [(str(l.id), l.finish_code, l.description) for l in est.lines if not l.alternate], legend)
    return FinishCheckOut(legend=legend, issues=[
        FinishIssueOut(line_id=int(i.line_ref), finish_code=i.finish_code, problem=i.problem) for i in issues])


@router.get("/estimates/{estimate_id}/bid.pdf", response_class=Response)
def bid_pdf(estimate_id: int, show_area_prices: bool = False, session: Session = Depends(get_session)):
    """The bid document: scope by area, base bid, alternates, inclusions and exclusions."""
    est = _get_estimate(session, estimate_id)
    project = session.get(Project, est.project_id)
    t, alts = _totals(est)
    by_area: dict[str, list[EstimateLine]] = defaultdict(list)
    for l in est.lines:
        if not l.alternate and l.kind != LineKind.LABOUR:
            by_area[l.area or "General"].append(l)
    cost_total = t.cost or Decimal(1)
    areas = []
    for name, lines in by_area.items():
        items = list(dict.fromkeys(
            f"{l.finish_code}: {l.description}" if l.finish_code and l.finish_code not in l.description else l.description
            for l in lines))
        area_cost = sum((_priced(l).extended for l in lines), Decimal(0))
        areas.append(BidArea(name, items, (area_cost / cost_total * t.bid_total).quantize(Decimal("0.01"))))
    data = BidData(
        company=settings.company_name, project=project.name,
        to=project.general_contractor or project.client, address=project.address,
        quote_no=f"{project.id}-{est.version}", areas=areas, bid_total=t.bid_total, alternates=alts,
        inclusions=split_items(est.inclusions), exclusions=split_items(est.exclusions),
    )
    pdf = render_pdf(data, show_area_prices)
    filename = f"bid-{project.id}-v{est.version}.pdf"
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})
