"""Request and response models. In Phase 1 these also become the LLM's output schemas."""
from datetime import date
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.models import MaterialCategory, ProjectStatus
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
