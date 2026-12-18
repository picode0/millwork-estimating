"""Every quantity in the system carries an explicit unit.

Unit conversions live here and nowhere else, because unit mistakes are the most
common estimating error.
"""
from decimal import Decimal
from enum import StrEnum


class Unit(StrEnum):
    EA = "EA"        # each (hinges, pulls, panels)
    LF = "LF"        # linear feet (edgebanding, base, crown, countertop run)
    SF = "SF"        # square feet (veneer, laminate)
    SHEET = "SHEET"  # full sheets (plywood, MDF, particleboard, PLAM)
    BF = "BF"        # board feet (solid lumber)
    BOX = "BOX"      # boxed hardware (screws, confirmats)
    GAL = "GAL"      # finishes and adhesives
    PAIR = "PAIR"    # drawer slides
    HR = "HR"        # labour hours
    DAY = "DAY"      # crew days, equipment rental
    LS = "LS"        # lump sum (allowances, subcontract quotes)


INCHES_PER_FOOT = Decimal(12)


def board_feet(thickness_in: Decimal, width_in: Decimal, length_ft: Decimal) -> Decimal:
    """Board feet for solid lumber: thickness (in) x width (in) x length (ft) / 12."""
    return thickness_in * width_in * length_ft / INCHES_PER_FOOT


def sheet_area_sf(width_in: Decimal, length_in: Decimal) -> Decimal:
    """Area of one sheet in square feet, e.g. 48 x 96 in -> 32 SF."""
    return width_in * length_in / (INCHES_PER_FOOT * INCHES_PER_FOOT)


def sf_to_sheets(area_sf: Decimal, width_in: Decimal = Decimal(48), length_in: Decimal = Decimal(96)) -> Decimal:
    """Sheets needed to cover an area, before waste. Not rounded: round after adding waste."""
    return area_sf / sheet_area_sf(width_in, length_in)


def with_waste(qty: Decimal, waste_pct: Decimal) -> Decimal:
    """Quantity including a waste allowance, e.g. 10 sheets at 15% -> 11.5."""
    return qty * (1 + Decimal(waste_pct) / 100)
