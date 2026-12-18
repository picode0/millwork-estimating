from decimal import Decimal as D

import pytest

from app.models import LineKind, MarkupMode
from app.services.pricing import PricedLine, compute_totals


def test_sobeys_estimate_is_reproduced():
    """Sobeys Tendering Quotation: materials 43,513.50, labour 34,700, OH 10%, margin 35%."""
    lines = [PricedLine(LineKind.MATERIAL, D(1), D("43513.50")), PricedLine(LineKind.LABOUR, D(1), D(34700))]
    t = compute_totals(lines, MarkupMode.PERCENT, D(10), MarkupMode.PERCENT, D(35))
    assert t.overhead == D("4351.35")
    assert t.subtotal == D("82564.85")
    assert t.price == D("127022.85")


def test_sobeys_discount_to_bid():
    lines = [PricedLine(LineKind.MATERIAL, D(1), D("43513.50")), PricedLine(LineKind.LABOUR, D(1), D(34700))]
    t = compute_totals(lines, MarkupMode.PERCENT, D(10), MarkupMode.PERCENT, D(35), discount=D("3022.85"))
    assert t.bid_total == D("124000.00")
    assert D(33) < t.margin_pct < D(34)


def test_fernie_flat_markups_are_reproduced():
    """Fernie: items 36,888.80, labour 48,400, OH flat 8,000, profit flat 40,000."""
    lines = [PricedLine(LineKind.UNIT_RATE, D(1), D("36888.80")), PricedLine(LineKind.LABOUR, D(1), D(48400))]
    t = compute_totals(lines, MarkupMode.FLAT, D(8000), MarkupMode.FLAT, D(40000))
    assert t.cost == D("85288.80") and t.subtotal == D("93288.80") and t.price == D("133288.80")


def test_waste_and_unpriced_lines():
    lines = [
        PricedLine(LineKind.MATERIAL, D(10), D(100), waste_pct=D(15)),  # 11.5 sheets
        PricedLine(LineKind.MATERIAL, D(4), None),                      # no price yet
    ]
    t = compute_totals(lines, MarkupMode.FLAT, D(0), MarkupMode.FLAT, D(0))
    assert t.cost == D("1150.00") and t.unpriced_lines == 1


def test_margin_must_be_below_100():
    with pytest.raises(ValueError):
        compute_totals([], MarkupMode.FLAT, D(0), MarkupMode.PERCENT, D(100))
