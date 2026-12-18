from datetime import date
from pathlib import Path

from app.services.importer import import_materials, import_prices, latest_price, read_rows

SEED = Path(__file__).resolve().parents[2] / "data" / "seed"
MATERIALS = "sku,name,category,unit,default_waste_pct\nMDF-34,3/4 MDF,sheet_goods,SHEET,12\nHINGE,Hinge,hardware,EA,2\n"


def test_import_is_idempotent(session):
    rows = read_rows(MATERIALS.encode(), "m.csv")
    first = import_materials(session, rows)
    second = import_materials(session, rows)
    assert (first.created, second.created, second.updated) == (2, 0, 2)


def test_bad_rows_are_reported_not_imported(session):
    bad = "sku,name,category,unit\nX1,Thing,not_a_category,SHEET\n"
    result = import_materials(session, read_rows(bad.encode(), "m.csv"))
    assert result.created == 0 and result.skipped == 1 and "category" in result.errors[0]


def test_price_unit_must_match_material(session):
    import_materials(session, read_rows(MATERIALS.encode(), "m.csv"))
    prices = "supplier,sku,price,unit,valid_from\nA,MDF-34,50,LF,2026-12-01\nA,NOPE,1,EA,2026-12-01\n"
    result = import_prices(session, read_rows(prices.encode(), "p.csv"))
    assert result.created == 0 and result.skipped == 2
    assert "priced per LF" in result.errors[0] and "unknown SKU" in result.errors[1]


def test_latest_price_picks_newest_valid_then_cheapest(session):
    import_materials(session, read_rows(MATERIALS.encode(), "m.csv"))
    prices = (
        "supplier,sku,price,unit,valid_from,valid_to\n"
        "A,MDF-34,50,SHEET,2026-01-01,\n"
        "A,MDF-34,55,SHEET,2026-06-01,\n"
        "B,MDF-34,53,SHEET,2026-06-01,\n"
        "C,MDF-34,40,SHEET,2026-07-01,2026-07-31\n"
    )
    import_prices(session, read_rows(prices.encode(), "p.csv"))
    mdf_id = 1
    assert latest_price(session, mdf_id, date(2026, 12, 1)).price == 53
    assert latest_price(session, mdf_id, date(2026, 7, 15)).price == 40
    assert latest_price(session, mdf_id, date(2026, 3, 1)).price == 50


def test_xlsx_import(session, tmp_path):
    from openpyxl import Workbook

    wb = Workbook()
    wb.active.append(["SKU", "Name", "Category", "Unit"])
    wb.active.append(["EB-1", "Edgebanding", "edgebanding", "LF"])
    path = tmp_path / "m.xlsx"
    wb.save(path)
    assert import_materials(session, read_rows(path.read_bytes(), "m.xlsx")).created == 1


def test_sample_seed_files_import_cleanly(session):
    m = import_materials(session, read_rows((SEED / "materials_sample.csv").read_bytes(), "x.csv"))
    p = import_prices(session, read_rows((SEED / "prices_sample.csv").read_bytes(), "x.csv"))
    assert not m.errors and not p.errors and m.created == 17 and p.created == 8
