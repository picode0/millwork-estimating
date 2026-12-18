"""Import the material catalog and supplier price lists from CSV or Excel.

Excel stays the exchange format: supplier price sheets come in, and later phases
export takeoff sheets out. Column names are matched case-insensitively.
"""
import csv
import io
from datetime import date
from decimal import InvalidOperation

from openpyxl import load_workbook
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Material, Supplier, SupplierPrice
from app.schemas import ImportResult, MaterialIn, SupplierPriceIn


def read_rows(content: bytes, filename: str) -> list[dict[str, str]]:
    """Rows as dicts with lower-cased, trimmed headers. Empty rows are dropped."""
    if filename.lower().endswith((".xlsx", ".xlsm")):
        sheet = load_workbook(io.BytesIO(content), read_only=True, data_only=True).active
        values = list(sheet.iter_rows(values_only=True))
        if not values:
            return []
        headers = [str(h or "").strip().lower() for h in values[0]]
        rows = [{h: ("" if v is None else str(v)).strip() for h, v in zip(headers, r)} for r in values[1:]]
    else:
        text = content.decode("utf-8-sig")
        reader = csv.DictReader(io.StringIO(text))
        rows = [{(k or "").strip().lower(): (v or "").strip() for k, v in r.items()} for r in reader]
    return [r for r in rows if any(r.values())]


def _clean(row: dict[str, str]) -> dict[str, str]:
    return {k: v for k, v in row.items() if v != ""}


def import_materials(session: Session, rows: list[dict[str, str]]) -> ImportResult:
    """Create or update materials by SKU."""
    result = ImportResult()
    existing = {m.sku: m for m in session.scalars(select(Material))}
    for line_no, row in enumerate(rows, start=2):
        try:
            data = MaterialIn.model_validate(_clean(row))
        except ValidationError as e:
            result.errors.append(f"row {line_no}: {_short(e)}")
            result.skipped += 1
            continue
        material = existing.get(data.sku)
        if material is None:
            material = Material(**data.model_dump())
            session.add(material)
            existing[data.sku] = material
            result.created += 1
        else:
            for field, value in data.model_dump().items():
                setattr(material, field, value)
            result.updated += 1
    session.commit()
    return result


def import_prices(session: Session, rows: list[dict[str, str]]) -> ImportResult:
    """Add supplier prices. Unknown SKUs are reported, never created silently."""
    result = ImportResult()
    materials = {m.sku: m for m in session.scalars(select(Material))}
    suppliers = {s.name.lower(): s for s in session.scalars(select(Supplier))}
    for line_no, row in enumerate(rows, start=2):
        row = _clean(row)
        row.setdefault("valid_from", date.today().isoformat())
        try:
            data = SupplierPriceIn.model_validate(row)
        except (ValidationError, InvalidOperation) as e:
            result.errors.append(f"row {line_no}: {_short(e)}")
            result.skipped += 1
            continue
        material = materials.get(data.sku)
        if material is None:
            result.errors.append(f"row {line_no}: unknown SKU '{data.sku}', add it to the catalog first")
            result.skipped += 1
            continue
        if data.unit != material.unit:
            result.errors.append(
                f"row {line_no}: {data.sku} is priced per {data.unit} but stocked per {material.unit}"
            )
            result.skipped += 1
            continue
        supplier = suppliers.get(data.supplier.lower())
        if supplier is None:
            supplier = Supplier(name=data.supplier)
            session.add(supplier)
            suppliers[data.supplier.lower()] = supplier
            session.flush()
        duplicate = session.scalar(
            select(SupplierPrice).where(
                SupplierPrice.supplier_id == supplier.id,
                SupplierPrice.material_id == material.id,
                SupplierPrice.valid_from == data.valid_from,
            )
        )
        if duplicate:
            duplicate.price, duplicate.valid_to, duplicate.quote_ref = data.price, data.valid_to, data.quote_ref
            result.updated += 1
        else:
            session.add(SupplierPrice(
                supplier=supplier, material=material, price=data.price, unit=data.unit,
                valid_from=data.valid_from, valid_to=data.valid_to, quote_ref=data.quote_ref,
            ))
            result.created += 1
        session.flush()
    session.commit()
    return result


def latest_price(session: Session, material_id: int, on: date | None = None) -> SupplierPrice | None:
    """The most recent price valid on a date (today by default), from any supplier."""
    on = on or date.today()
    return session.scalar(
        select(SupplierPrice)
        .where(SupplierPrice.material_id == material_id, SupplierPrice.valid_from <= on)
        .where((SupplierPrice.valid_to.is_(None)) | (SupplierPrice.valid_to >= on))
        .order_by(SupplierPrice.valid_from.desc(), SupplierPrice.price.asc())
        .limit(1)
    )


def _short(e: Exception) -> str:
    if isinstance(e, ValidationError):
        return "; ".join(f"{'.'.join(map(str, err['loc']))}: {err['msg']}" for err in e.errors())
    return str(e)


