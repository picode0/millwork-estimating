"""Estimates and their takeoff lines.

Two estimating styles seen in practice are both supported:
- material build-up (Sobeys): material lines + labour lines + overhead + margin
- unit rate (Fernie): "supply & install" lines whose rate bundles material and labour
Overhead and profit can each be a percentage or a flat amount; a discount comes last.
"""
from datetime import datetime
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import Boolean, DateTime, Enum, Float, ForeignKey, Integer, Numeric, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base
from app.units import Unit


class EstimateStatus(StrEnum):
    DRAFT = "draft"
    SUBMITTED = "submitted"
    SUPERSEDED = "superseded"


class MarkupMode(StrEnum):
    PERCENT = "percent"  # overhead: % of non-labour cost; profit: margin % of selling price
    FLAT = "flat"        # a dollar amount


class LineKind(StrEnum):
    MATERIAL = "material"        # sheet goods, laminate, hardware, ...
    UNIT_RATE = "unit_rate"      # supply & install item priced per unit (bundles labour)
    LABOUR = "labour"
    SUBCONTRACT = "subcontract"  # CNC, stone fabrication, film, ...
    OTHER = "other"              # delivery, travel, equipment


class Estimate(Base):
    __tablename__ = "estimate"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("project.id"), index=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    name: Mapped[str] = mapped_column(String(200), default="Bid estimate")
    status: Mapped[EstimateStatus] = mapped_column(
        Enum(EstimateStatus, native_enum=False, length=16), default=EstimateStatus.DRAFT
    )
    overhead_mode: Mapped[MarkupMode] = mapped_column(Enum(MarkupMode, native_enum=False, length=16), default=MarkupMode.PERCENT)
    overhead_value: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("10"))
    profit_mode: Mapped[MarkupMode] = mapped_column(Enum(MarkupMode, native_enum=False, length=16), default=MarkupMode.PERCENT)
    profit_value: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("35"))
    discount: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0"))
    notes: Mapped[str | None] = mapped_column(Text)
    # Printed on the bid. One item per line.
    inclusions: Mapped[str | None] = mapped_column(Text)
    exclusions: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    lines: Mapped[list["EstimateLine"]] = relationship(
        back_populates="estimate", cascade="all, delete-orphan", order_by="EstimateLine.id"
    )


class EstimateLine(Base):
    """A takeoff row. Lines drafted by the LLM keep their source page and confidence
    and stay unreviewed until the estimator confirms them."""

    __tablename__ = "estimate_line"

    id: Mapped[int] = mapped_column(primary_key=True)
    estimate_id: Mapped[int] = mapped_column(ForeignKey("estimate.id"), index=True)
    kind: Mapped[LineKind] = mapped_column(Enum(LineKind, native_enum=False, length=16))
    area: Mapped[str | None] = mapped_column(String(200))       # e.g. "Reception desk", "Level 3 kitchenette"
    finish_code: Mapped[str | None] = mapped_column(String(32))  # e.g. PL1, PL-606, SS1, QZ-1
    description: Mapped[str] = mapped_column(Text)
    material_id: Mapped[int | None] = mapped_column(ForeignKey("material.id"))
    quantity: Mapped[Decimal | None] = mapped_column(Numeric(12, 3))
    unit: Mapped[Unit | None] = mapped_column(Enum(Unit, native_enum=False, length=16))
    waste_pct: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=Decimal("0"))
    unit_cost: Mapped[Decimal | None] = mapped_column(Numeric(12, 4))
    source_page_id: Mapped[int | None] = mapped_column(ForeignKey("doc_page.id"))
    source_ref: Mapped[str | None] = mapped_column(String(100))  # "A800 detail 02", "A2.5 P.8"
    confidence: Mapped[float | None] = mapped_column(Float)      # set by the LLM; None when typed by a person
    drafted_by_ai: Mapped[bool] = mapped_column(Boolean, default=False)
    reviewed: Mapped[bool] = mapped_column(Boolean, default=False)
    notes: Mapped[str | None] = mapped_column(Text)
    # Lines with an alternate name (e.g. "Counter option 2: PL3 laminate") are left out of the base
    # bid and priced separately, so the bid can show "add/deduct" prices for options the drawings ask for.
    alternate: Mapped[str | None] = mapped_column(String(100))

    estimate: Mapped[Estimate] = relationship(back_populates="lines")
