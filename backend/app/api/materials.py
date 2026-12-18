from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.db import get_session
from app.models import Material, MaterialCategory
from app.schemas import ImportResult, MaterialIn, MaterialOut
from app.services.importer import import_materials, import_prices, latest_price, read_rows

router = APIRouter(prefix="/materials", tags=["materials"])


def _out(session: Session, m: Material) -> MaterialOut:
    out = MaterialOut.model_validate(m)
    price = latest_price(session, m.id)
    if price:
        out.latest_price = price.price
        out.latest_price_supplier = price.supplier.name
    return out


@router.get("", response_model=list[MaterialOut])
def list_materials(
    q: str | None = Query(None, description="Search SKU, name or species/grade"),
    category: MaterialCategory | None = None,
    session: Session = Depends(get_session),
):
    stmt = select(Material).order_by(Material.category, Material.name)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(or_(Material.sku.ilike(like), Material.name.ilike(like), Material.species_grade.ilike(like)))
    if category:
        stmt = stmt.where(Material.category == category)
    return [_out(session, m) for m in session.scalars(stmt)]


@router.get("/{material_id}", response_model=MaterialOut)
def get_material(material_id: int, session: Session = Depends(get_session)):
    m = session.get(Material, material_id)
    if not m:
        raise HTTPException(404, "Material not found")
    return _out(session, m)


@router.post("", response_model=MaterialOut, status_code=201)
def create_material(data: MaterialIn, session: Session = Depends(get_session)):
    if session.scalar(select(Material).where(Material.sku == data.sku)):
        raise HTTPException(409, f"SKU {data.sku} already exists")
    m = Material(**data.model_dump())
    session.add(m)
    session.commit()
    return _out(session, m)


@router.post("/import", response_model=ImportResult)
async def upload_catalog(file: UploadFile, session: Session = Depends(get_session)):
    """Upload materials.csv or .xlsx (see data/seed/materials_template.csv)."""
    return import_materials(session, read_rows(await file.read(), file.filename or ""))


@router.post("/prices/import", response_model=ImportResult)
async def upload_prices(file: UploadFile, session: Session = Depends(get_session)):
    """Upload a supplier price list (see data/seed/prices_template.csv)."""
    return import_prices(session, read_rows(await file.read(), file.filename or ""))
