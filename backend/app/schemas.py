"""Request and response models. In Phase 1 these also become the LLM's output schemas."""
from datetime import date
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.models import DocumentKind, EstimateStatus, LineKind, MarkupMode, MaterialCategory, ProjectStatus
from app.units import Unit


class MaterialIn(BaseModel):
    sku: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=200)
    category: MaterialCategory
    unit: Unit
    species_grade: str | None = None
    thickness_in: Decimal | None = None
    width_in: Decimal | None = None
    length_in: Decimal | None = None
    default_waste_pct: Decimal = Decimal("0")
    notes: str | None = None


class MaterialOut(MaterialIn):
    model_config = ConfigDict(from_attributes=True)
    id: int
    latest_price: Decimal | None = None
    latest_price_supplier: str | None = None


class SupplierPriceIn(BaseModel):
    supplier: str
    sku: str
    price: Decimal = Field(ge=0)
    unit: Unit
    valid_from: date
    valid_to: date | None = None
    quote_ref: str | None = None


class ProjectIn(BaseModel):
    name: str
    client: str | None = None
    general_contractor: str | None = None
    address: str | None = None
    bid_due: date | None = None
    status: ProjectStatus = ProjectStatus.BIDDING
    notes: str | None = None


class ProjectOut(ProjectIn):
    model_config = ConfigDict(from_attributes=True)
    id: int


class ImportResult(BaseModel):
    created: int = 0
    updated: int = 0
    skipped: int = 0
    errors: list[str] = []


# ---- Documents -------------------------------------------------------------

class DocPageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    page_no: int
    sheet_no: str | None
    millwork_score: float
    is_millwork: bool
    user_override: bool | None
    score_reasons: str | None


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    project_id: int
    filename: str
    kind: DocumentKind
    revision: int
    page_count: int
    millwork_pages: list[int] = []


class PageOverride(BaseModel):
    is_millwork: bool


# ---- Estimates -------------------------------------------------------------

class EstimateIn(BaseModel):
    name: str = "Bid estimate"
    overhead_mode: MarkupMode = MarkupMode.PERCENT
    overhead_value: Decimal = Decimal("10")
    profit_mode: MarkupMode = MarkupMode.PERCENT
    profit_value: Decimal = Decimal("35")
    discount: Decimal = Decimal("0")
    notes: str | None = None
    inclusions: str | None = None
    exclusions: str | None = None


class EstimateLineIn(BaseModel):
    kind: LineKind
    description: str
    area: str | None = None
    finish_code: str | None = None
    material_id: int | None = None
    quantity: Decimal | None = None
    unit: Unit | None = None
    waste_pct: Decimal = Decimal("0")
    unit_cost: Decimal | None = None
    source_ref: str | None = None
    reviewed: bool = True
    notes: str | None = None
    alternate: str | None = None


class EstimateLinePatch(BaseModel):
    """Partial update: the estimator fixes a quantity, adds a price, or marks a line reviewed."""
    description: str | None = None
    area: str | None = None
    finish_code: str | None = None
    material_id: int | None = None
    quantity: Decimal | None = None
    unit: Unit | None = None
    waste_pct: Decimal | None = None
    unit_cost: Decimal | None = None
    reviewed: bool | None = None
    notes: str | None = None
    alternate: str | None = None


class EstimateLineOut(EstimateLineIn):
    model_config = ConfigDict(from_attributes=True)
    id: int
    source_page_id: int | None
    confidence: float | None
    drafted_by_ai: bool
    extended: Decimal = Decimal("0")


class TotalsOut(BaseModel):
    by_kind: dict[str, Decimal]
    cost: Decimal
    overhead: Decimal
    subtotal: Decimal
    profit: Decimal
    price: Decimal
    discount: Decimal
    bid_total: Decimal
    margin_pct: Decimal
    unpriced_lines: int
    unreviewed_lines: int
    alternates: dict[str, Decimal] = {}


class EstimateOut(EstimateIn):
    model_config = ConfigDict(from_attributes=True)
    id: int
    project_id: int
    version: int
    status: EstimateStatus
    lines: list[EstimateLineOut]
    totals: TotalsOut


class ExtractionResult(BaseModel):
    lines_added: int
    finishes: list[str]
    questions: list[str]


class FinishIssueOut(BaseModel):
    line_id: int
    finish_code: str | None
    problem: str


class FinishCheckOut(BaseModel):
    legend: dict[str, str]
    issues: list[FinishIssueOut]
