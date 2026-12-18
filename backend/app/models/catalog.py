"""Material catalog and supplier prices.

A Material is shared by estimates, stock and purchases (later phases), so leftovers
from one job are found automatically when the next job needs the same item.
"""
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import Date, DateTime, Enum, ForeignKey, Numeric, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base
from app.units import Unit


class MaterialCategory(StrEnum):
    SHEET_GOODS = "sheet_goods"
    SOLID_WOOD = "solid_wood"
    VENEER = "veneer"
    LAMINATE = "laminate"
    SOLID_SURFACE = "solid_surface"
    EDGEBANDING = "edgebanding"
    HARDWARE = "hardware"
    FINISH = "finish"
    FASTENER = "fastener"
    OTHER = "other"


class Material(Base):
    __tablename__ = "material"

    id: Mapped[int] = mapped_column(primary_key=True)
    sku: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(200))
    category: Mapped[MaterialCategory] = mapped_column(Enum(MaterialCategory, native_enum=False, length=32))
    species_grade: Mapped[str | None] = mapped_column(String(100))  # e.g. "White oak, rift, A1"
    thickness_in: Mapped[Decimal | None] = mapped_column(Numeric(8, 4))
    width_in: Mapped[Decimal | None] = mapped_column(Numeric(8, 3))
    length_in: Mapped[Decimal | None] = mapped_column(Numeric(8, 3))
    unit: Mapped[Unit] = mapped_column(Enum(Unit, native_enum=False, length=16))
    default_waste_pct: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=Decimal("0"))
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    prices: Mapped[list["SupplierPrice"]] = relationship(back_populates="material", cascade="all, delete-orphan")


class Supplier(Base):
    __tablename__ = "supplier"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200), unique=True)
    contact: Mapped[str | None] = mapped_column(String(200))
    notes: Mapped[str | None] = mapped_column(Text)

    prices: Mapped[list["SupplierPrice"]] = relationship(back_populates="supplier")


class SupplierPrice(Base):
    """One quoted price. Prices are never overwritten: a new quote is a new row."""

    __tablename__ = "supplier_price"
    __table_args__ = (UniqueConstraint("supplier_id", "material_id", "valid_from", name="uq_price_per_day"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    supplier_id: Mapped[int] = mapped_column(ForeignKey("supplier.id"))
    material_id: Mapped[int] = mapped_column(ForeignKey("material.id"))
    price: Mapped[Decimal] = mapped_column(Numeric(12, 4))  # per material unit, in your currency
    unit: Mapped[Unit] = mapped_column(Enum(Unit, native_enum=False, length=16))
    valid_from: Mapped[date] = mapped_column(Date)
    valid_to: Mapped[date | None] = mapped_column(Date)
    quote_ref: Mapped[str | None] = mapped_column(String(100))

    supplier: Mapped[Supplier] = relationship(back_populates="prices")
    material: Mapped[Material] = relationship(back_populates="prices")
