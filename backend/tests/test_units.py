from decimal import Decimal as D

from app.units import board_feet, sf_to_sheets, sheet_area_sf, with_waste


def test_board_feet():
    assert board_feet(D(1), D(6), D(8)) == D(4)


def test_sheet_area_and_sheets():
    assert sheet_area_sf(D(48), D(96)) == D(32)
    assert sf_to_sheets(D(64)) == D(2)


def test_waste():
    assert with_waste(D(10), D(15)) == D("11.5")
