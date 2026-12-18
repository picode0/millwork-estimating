"""Cabinet list -> materials and hardware.

Claude is good at counting what it sees (doors, drawers, bins, widths) and unreliable at
adding up laminate areas, which depend on house rules about which faces get laminate.
So the takeoff asks Claude for a cabinet list, and this module does the arithmetic with
the rules in docs/estimating_rules.toml. Every number here can be traced to a cabinet.
"""
import math
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

from app.services.rules import Rules

SQIN_PER_SF = Decimal(144)


class DraftCabinet(BaseModel):
    area: str = Field(description="Same area names as the takeoff lines, e.g. 'Level 2 kitchenette'")
    label: str = Field(description="Short name, e.g. '4-bin base', 'sink base', 'MW tower', 'fridge bulkhead'")
    type: Literal["base", "upper", "tall", "open", "panel"] = Field(
        description="base/upper/tall boxes; open = open shelving or appliance opening with no doors; "
                    "panel = bulkhead, filler, end panel or cladding counted as one flat face")
    width_in: float = Field(description="Width in inches, from the dimension strings")
    height_in: float | None = Field(description="Overall height in inches including toe kick; null if not dimensioned")
    depth_in: float | None = Field(description="Depth in inches; null if not dimensioned")
    doors: int = 0
    drawers: int = 0
    bin_pullouts: int = Field(0, description="Trash/recycling pull-outs")
    adjustable_shelves: int | None = Field(None, description="If shown; null to use the default for the type")
    exposed_ends: int = Field(0, description="0, 1 or 2 finished gables")
    finish_code: str | None = Field(description="Exterior finish code from the legend, e.g. PL1")
    source_sheet: str
    source_page: int = Field(description="1-based page number within the PDF you were given")
    confidence: float
    notes: str | None = None


class DraftSupport(BaseModel):
    area: str
    kind: Literal["counter_bracket", "floating_shelf_bracket"]
    length_in: float = Field(description="Length of the counter or shelf the brackets carry")
    shown_count: int = Field(description="Brackets tagged or drawn on the elevation (0 if not shown)")
    source_sheet: str
    source_page: int


@dataclass
class ComputedLine:
    area: str
    category: str
    finish_code: str | None
    description: str
    quantity: Decimal
    unit: str
    waste_pct: Decimal
    source_sheet: str
    source_page: int | None
    confidence: float
    notes: str


def _dims(c: DraftCabinet, r: Rules) -> tuple[Decimal, Decimal, Decimal]:
    kind = "base" if c.type in ("base", "open", "panel") else c.type
    w = Decimal(str(c.width_in))
    h = Decimal(str(c.height_in)) if c.height_in else r.num("cabinet", f"{kind}_height_in")
    d = Decimal(str(c.depth_in)) if c.depth_in else r.num("cabinet", f"{kind}_depth_in")
    return w, h, d


def _front_height(c: DraftCabinet, h: Decimal, r: Rules) -> Decimal:
    return h - r.num("cabinet", "toe_kick_in") if c.type == "base" else h


def _hinges_per_door(door_h: Decimal, r: Rules) -> int:
    if door_h <= 40:
        return int(r.get("hardware", "hinges_per_door_up_to_40in"))
    if door_h <= 60:
        return int(r.get("hardware", "hinges_per_door_up_to_60in"))
    return int(r.get("hardware", "hinges_per_door_taller"))


def cabinet_faces(c: DraftCabinet, r: Rules) -> tuple[Decimal, Decimal]:
    """(exterior laminate sq in, carcass panel sq in) for one cabinet."""
    w, h, d = _dims(c, r)
    faces = r.data["laminate_faces"]
    if c.type == "panel":
        return w * h, w * h  # the face, and the substrate behind it
    front_h = _front_height(c, h, r)
    box_h = front_h if c.type == "base" else h
    shelves = c.adjustable_shelves
    if shelves is None:
        shelves = 0 if c.type == "open" else int(r.get("cabinet", f"shelves_{c.type}"))
    carcass = 2 * d * box_h + 2 * w * d + w * box_h + shelves * w * d
    lam = Decimal(0)
    if faces["fronts"] and c.type != "open":
        lam += w * front_h
    if faces["exposed_ends"]:
        lam += c.exposed_ends * d * h
    if faces["toe_kick"] and c.type == "base":
        lam += w * r.num("cabinet", "toe_kick_in")
    if faces["open_interior"] and c.type == "open":
        lam += 2 * d * box_h + 2 * w * d + w * box_h
    return lam, carcass


def expand(cabinets: list[DraftCabinet], supports: list[DraftSupport], rules: Rules | None = None) -> list[ComputedLine]:
    """Roll cabinets up into one line per area and material, with the arithmetic in notes."""
    r = rules or Rules()
    sheet_sf = r.num("sheet", "width_in") * r.num("sheet", "length_in") / SQIN_PER_SF
    lam: dict[tuple[str, str | None], list] = defaultdict(lambda: [Decimal(0), [], [], 1.0])
    carcass: dict[str, list] = defaultdict(lambda: [Decimal(0), [], [], 1.0])
    hw: dict[tuple[str, str], list] = defaultdict(lambda: [0, [], [], 1.0])

    def add(bucket, key, qty, why, sheet, conf):
        b = bucket[key]
        b[0] += qty
        b[1].append(why)
        if sheet not in b[2]:
            b[2].append(sheet)
        b[3] = min(b[3], conf)

    for c in cabinets:
        w, h, d = _dims(c, r)
        lam_in, carc_in = cabinet_faces(c, r)
        tag = f"{c.label} {c.width_in:g}\""
        if lam_in:
            add(lam, (c.area, c.finish_code), lam_in, f"{tag}: {lam_in / SQIN_PER_SF:.1f}", c.source_sheet, c.confidence)
        add(carcass, c.area, carc_in, f"{tag}: {carc_in / SQIN_PER_SF:.1f}", c.source_sheet, c.confidence)
        door_h = _front_height(c, h, r)
        counts = {
            "hinge": c.doors * _hinges_per_door(door_h, r),
            "slide": c.drawers * int(r.get("hardware", "slide_pairs_per_drawer"))
                     + c.bin_pullouts * int(r.get("hardware", "slide_pairs_per_bin")),
            "pull": c.doors * int(r.get("hardware", "pulls_per_door"))
                    + c.drawers * int(r.get("hardware", "pulls_per_drawer"))
                    + c.bin_pullouts * int(r.get("hardware", "pulls_per_bin")),
            "bin": c.bin_pullouts,
        }
        for k, n in counts.items():
            if n:
                add(hw, (c.area, k), n, f"{tag}: {n}", c.source_sheet, c.confidence)

    for s in supports:
        spacing = r.num("supports", f"{s.kind}_spacing_in")
        by_rule = math.ceil(Decimal(str(s.length_in)) / spacing) + 1
        n = max(s.shown_count, by_rule)
        add(hw, (s.area, s.kind), n,
            f"{s.length_in:g}\" run: {s.shown_count} shown, {by_rule} by {spacing:g}\" spacing -> {n}",
            s.source_sheet, 0.7)

    out: list[ComputedLine] = []
    for (area, code), (sq_in, why, sheets, conf) in lam.items():
        out.append(ComputedLine(area, "laminate", code, f"Laminate {code or '(no finish code)'}, cabinet faces",
                                (sq_in / SQIN_PER_SF).quantize(Decimal("0.1")), "SF", r.waste("laminate"),
                                ", ".join(sheets), None, conf, "SF by cabinet: " + "; ".join(why)))
    for area, (sq_in, why, sheets, conf) in carcass.items():
        sf = sq_in / SQIN_PER_SF
        waste = r.waste("sheet_goods")
        n = math.ceil(sf * (1 + waste / 100) / sheet_sf)
        out.append(ComputedLine(area, "sheet_goods", None,
                                f"{r.get('cabinet', 'interior_material')} carcass panels",
                                Decimal(n), "SHEET", Decimal(0), ", ".join(sheets), None, conf,
                                f"{sf:.1f} SF + {waste:g}% waste / {sheet_sf:g} SF per sheet = {n} sheets. "
                                "By cabinet: " + "; ".join(why)))
    names = {
        "hinge": ("Hinge (per hardware list)", "EA"), "slide": ("Drawer slide (per hardware list)", "PAIR"),
        "pull": ("Pull (per hardware list)", "EA"), "bin": ("Trash bin (per hardware list)", "EA"),
        "counter_bracket": ("Counter support bracket (per hardware list)", "EA"),
        "floating_shelf_bracket": ("Floating shelf bracket (per hardware list)", "EA"),
    }
    for (area, k), (n, why, sheets, conf) in hw.items():
        desc, unit = names[k]
        out.append(ComputedLine(area, "hardware", None, desc, Decimal(n), unit, r.waste("hardware"),
                                ", ".join(sheets), None, conf, "; ".join(why)))
    out.sort(key=lambda l: (l.area, ["laminate", "sheet_goods", "hardware"].index(l.category), l.description))
    return out
