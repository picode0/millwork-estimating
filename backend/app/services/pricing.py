"""Turn takeoff lines into a bid price.

    cost       = materials + unit-rate items + labour + subcontract + other
    overhead   = percent of all non-labour cost, or a flat amount
    subtotal   = cost + overhead
    price      = subtotal / (1 - margin)        when profit is a margin %
               = subtotal + profit              when profit is a flat amount
    bid        = price - discount

These match the two real estimates on file:
    Sobeys:  overhead 10% of materials, margin 35% -> 127,022.85, bid 124,000 after discount
    Fernie:  overhead flat 8,000, profit flat 40,000 -> 133,288.80, bid 130,000 after discount
"""
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

from app.models import LineKind, MarkupMode
from app.units import with_waste

CENT = Decimal("0.01")


@dataclass
class PricedLine:
    kind: LineKind
    quantity: Decimal | None
    unit_cost: Decimal | None
    waste_pct: Decimal = Decimal(0)

    @property
    def extended(self) -> Decimal:
        if self.quantity is None or self.unit_cost is None:
            return Decimal(0)
        return with_waste(self.quantity, self.waste_pct) * self.unit_cost


@dataclass
class Totals:
    by_kind: dict[str, Decimal] = field(default_factory=dict)
    cost: Decimal = Decimal(0)
    overhead: Decimal = Decimal(0)
    subtotal: Decimal = Decimal(0)
    profit: Decimal = Decimal(0)
    price: Decimal = Decimal(0)
    discount: Decimal = Decimal(0)
    bid_total: Decimal = Decimal(0)
    margin_pct: Decimal = Decimal(0)  # profit after discount, as % of bid
    unpriced_lines: int = 0


def compute_totals(
    lines: list[PricedLine],
    overhead_mode: MarkupMode,
    overhead_value: Decimal,
    profit_mode: MarkupMode,
    profit_value: Decimal,
    discount: Decimal = Decimal(0),
) -> Totals:
    t = Totals()
    for kind in LineKind:
        t.by_kind[kind.value] = Decimal(0)
    for line in lines:
        if line.quantity is None or line.unit_cost is None:
            t.unpriced_lines += 1
        t.by_kind[line.kind.value] += line.extended
    t.cost = sum(t.by_kind.values(), Decimal(0))

    if overhead_mode == MarkupMode.PERCENT:
        non_labour = t.cost - t.by_kind[LineKind.LABOUR.value]
        t.overhead = non_labour * overhead_value / 100
    else:
        t.overhead = overhead_value
    t.subtotal = t.cost + t.overhead

    if profit_mode == MarkupMode.PERCENT:
        if not Decimal(0) <= profit_value < Decimal(100):
            raise ValueError("Margin must be between 0 and 100 percent")
        t.price = t.subtotal / (1 - profit_value / 100)
        t.profit = t.price - t.subtotal
    else:
        t.profit = profit_value
        t.price = t.subtotal + t.profit

    t.discount = discount
    t.bid_total = t.price - discount
    if t.bid_total > 0:
        t.margin_pct = (t.bid_total - t.subtotal) / t.bid_total * 100

    for name in ("cost", "overhead", "subtotal", "profit", "price", "discount", "bid_total", "margin_pct"):
        setattr(t, name, getattr(t, name).quantize(CENT, ROUND_HALF_UP))
    t.by_kind = {k: v.quantize(CENT, ROUND_HALF_UP) for k, v in t.by_kind.items()}
    return t


def price_alternates(
    lines_by_alternate: dict[str, list[PricedLine]],
    overhead_mode: MarkupMode,
    overhead_value: Decimal,
    profit_mode: MarkupMode,
    profit_value: Decimal,
) -> dict[str, Decimal]:
    """Selling price of each alternate on its own.

    Percent overhead and margin apply as on the base bid. Flat overhead and flat profit belong to
    the base bid and are not added again, so with flat markups an alternate is priced at cost.
    """
    out = {}
    for name, lines in lines_by_alternate.items():
        t = compute_totals(
            lines,
            overhead_mode, overhead_value if overhead_mode == MarkupMode.PERCENT else Decimal(0),
            profit_mode, profit_value if profit_mode == MarkupMode.PERCENT else Decimal(0),
        )
        out[name] = t.price
    return out
