"""Phase 1 part 2: cabinet list -> materials, finish check, alternates, bid PDF."""
from decimal import Decimal

import pymupdf
import pytest

from app.services import finish_check
from app.services.cabinets import DraftCabinet, DraftSupport, cabinet_faces, expand
from app.services.extraction import TakeoffDraft
from app.services.rules import Rules
from tests.pdf_fixtures import MILLWORK_SHEET, make_pdf

L2 = "Level 2 kitchenette"


@pytest.fixture(autouse=True)
def tmp_storage(tmp_path, monkeypatch):
    monkeypatch.setattr("app.services.storage.settings.storage_dir", str(tmp_path))


def cab(label, type_, width, area=L2, **kw):
    return DraftCabinet(area=area, label=label, type=type_, width_in=width, height_in=kw.pop("h", None),
                        depth_in=kw.pop("d", None), finish_code="PL1", source_sheet="A801 02", source_page=1,
                        confidence=0.8, **kw)


# Sobeys A801 detail 02/03, Level 2 kitchenette, as Claude would list it.
SOBEYS_L2 = [
    cab("4-bin base", "base", 58, bin_pullouts=4),
    cab("double door", "base", 36, doors=2),
    cab("sink base", "base", 31.75, doors=2),
    cab("3-drawer", "base", 36, drawers=3),
    cab("double door", "base", 27, doors=2, exposed_ends=1),
    cab("MW tower", "open", 27, h=36.5, d=24),
    cab("fridge bulkhead", "panel", 105.75, h=23.5),
]
SOBEYS_L2_SUPPORTS = [
    DraftSupport(area=L2, kind="counter_bracket", length_in=212.5, shown_count=7, source_sheet="A801 03", source_page=1),
    DraftSupport(area=L2, kind="floating_shelf_bracket", length_in=52, shown_count=0, source_sheet="A801 02", source_page=1),
    DraftSupport(area=L2, kind="floating_shelf_bracket", length_in=52, shown_count=0, source_sheet="A801 02", source_page=1),
]


def test_hardware_from_cabinet_list_matches_sobeys_estimate():
    """RAPI's Tendering Quotation for Level 2: 13 pulls, 12 hinges, 7 slide pairs, 4 bins,
    6 floating shelf brackets, 10 support brackets."""
    lines = {l.description: l.quantity for l in expand(SOBEYS_L2, SOBEYS_L2_SUPPORTS) if l.category == "hardware"}
    assert lines == {
        "Counter support bracket (per hardware list)": 10,
        "Drawer slide (per hardware list)": 7,
        "Floating shelf bracket (per hardware list)": 6,
        "Hinge (per hardware list)": 12,
        "Pull (per hardware list)": 13,
        "Trash bin (per hardware list)": 4,
    }


def test_laminate_and_carcass_are_traceable():
    lines = expand(SOBEYS_L2, SOBEYS_L2_SUPPORTS)
    lam = next(l for l in lines if l.category == "laminate")
    sheets = next(l for l in lines if l.category == "sheet_goods")
    assert lam.finish_code == "PL1" and lam.unit == "SF" and lam.waste_pct == 10
    assert "sink base 31.75\"" in lam.notes  # every cabinet's share is listed
    assert sheets.unit == "SHEET" and sheets.quantity == 8 and "10% waste" in sheets.notes


def test_rules_change_the_numbers():
    base = cab("double door", "base", 36, doors=2)
    lam_default, _ = cabinet_faces(base, Rules())
    with_toe, _ = cabinet_faces(base, Rules({"laminate_faces": {"toe_kick": True}}))
    assert with_toe - lam_default == 36 * 4
    tall = cab("pantry", "tall", 30, doors=2)
    hinges = next(l for l in expand([tall], [], Rules()) if l.description.startswith("Hinge"))
    assert hinges.quantity == 8  # 80" doors -> 4 hinges each


def test_rules_file_overrides_defaults(tmp_path):
    f = tmp_path / "rules.toml"
    f.write_text("[waste]\nlaminate = 15\n")
    r = Rules.load(f)
    assert r.waste("laminate") == 15 and r.waste("sheet_goods") == 10
    assert Rules.load(tmp_path / "missing.toml").waste("laminate") == 10


SOBEYS_LEGEND = """MILLWORK FINISHES:
PL1: LAMINATE
COMPANY: ARBORITE
COLOUR: NATURAL ARTISAN WALNUT
CODE: W2001-AW

PL2: METALLIC LAMINATE BASE
COMPANY: WILSONART
COLOUR: GUNMETAL GREY 6102
COUNTER OPTION 1:
SS1: SOLID SURFACE COUNTER
COMPANY: CORIAN
HARDWARE ITEMS:"""


def test_finish_check_catches_the_sobeys_substitutions():
    legend = finish_check.parse_legend(SOBEYS_LEGEND)
    assert set(legend) == {"PL1", "PL2", "SS1"} and "W2001-AW" in legend["PL1"]
    assert "HARDWARE" not in legend["SS1"]
    issues = finish_check.check([
        ("1", "PL1", "Sap Walnut 8221-38, Fine Velvet Finish"),
        ("2", "PL4", "Snow White, Mist D515"),
        ("3", "PL1", "Arborite Natural Artisan Walnut W2001-AW"),
        ("4", "PL2", "Gunmetal Grey 6102"),
        ("5", None, "Wood"),
    ], legend)
    assert [(i.line_ref, i.finish_code) for i in issues] == [("1", "PL1"), ("2", "PL4")]
    assert "8221-38" in issues[0].problem and "W2001-AW" in issues[0].problem
    assert "not in the drawings' finish legend" in issues[1].problem


def _setup(client, legend_page=True):
    pid = client.post("/projects", json={"name": "Sobeys HQ", "general_contractor": "Fillmore",
                                         "address": "1020-64 Avenue NE, Calgary"}).json()["id"]
    pages = [(MILLWORK_SHEET, "A800")] + ([(SOBEYS_LEGEND, "A801")] if legend_page else [])
    client.post(f"/projects/{pid}/documents", files={"file": ("set.pdf", make_pdf(pages), "application/pdf")},
                data={"kind": "drawings"})
    est = client.post(f"/projects/{pid}/estimates", json={
        "overhead_mode": "percent", "overhead_value": 10, "profit_mode": "percent", "profit_value": 35,
        "inclusions": "Supply and install of millwork on A800-A802\nShop drawings",
        "exclusions": "- Plumbing and electrical connections\n- Backing by others",
    }).json()
    return pid, est["id"]


def _line(client, eid, **kw):
    body = {"kind": "material", "quantity": 1, "unit": "LS", **kw}
    return client.post(f"/estimates/{eid}/lines", json=body).json()


def test_alternates_are_priced_outside_the_base_bid(client):
    _, eid = _setup(client)
    _line(client, eid, area="Level 1", finish_code="SS1", description="Corian counters", unit_cost=650)
    _line(client, eid, area="Level 1", finish_code="PL3", description="Laminate counters", unit_cost=-325,
          alternate="Counter option 2: PL3 laminate in lieu of SS1")
    t = client.get(f"/estimates/{eid}").json()["totals"]
    assert t["cost"] == "650.00"  # the alternate stays out of the base
    assert t["price"] == "1100.00"  # (650 + 10%) / 0.65
    assert t["alternates"] == {"Counter option 2: PL3 laminate in lieu of SS1": "-550.00"}


def test_finish_check_endpoint(client):
    _, eid = _setup(client)
    bad = _line(client, eid, area="Reception", finish_code="PL1", description="Sap Walnut 8221-38")
    _line(client, eid, area="Reception", finish_code="PL1", description="Arborite W2001-AW")
    r = client.get(f"/estimates/{eid}/finish-check").json()
    assert "PL1" in r["legend"]
    assert [i["line_id"] for i in r["issues"]] == [bad["id"]]


def test_bid_pdf(client):
    _, eid = _setup(client)
    _line(client, eid, area="Reception desk", finish_code="QZ1", description="Quartz top", unit_cost=10000)
    _line(client, eid, area="Level 1 kitchenette", finish_code="SS1", description="Corian counters", unit_cost=1050)
    _line(client, eid, area="Level 1 kitchenette", kind="labour", description="Shop labour", unit_cost=5000)
    _line(client, eid, area="Level 1 kitchenette", finish_code="PL3", description="Laminate counters",
          unit_cost=-500, alternate="Counter option 2")
    r = client.get(f"/estimates/{eid}/bid.pdf?show_area_prices=true")
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    text = pymupdf.open(stream=r.content, filetype="pdf")[0].get_text()
    bid = client.get(f"/estimates/{eid}").json()["totals"]["bid_total"]
    assert f"${Decimal(bid):,.2f}" in text
    for expected in ("Rich Asset Projects Inc.", "Sobeys HQ", "Fillmore", "Reception desk", "QZ1: Quartz top",
                     "Counter option 2", "Plumbing and electrical connections", "Shop drawings"):
        assert expected in text, expected
    assert "Shop labour" not in text  # labour is priced, not listed as scope


def test_draft_from_documents_expands_cabinets(client, monkeypatch):
    _, eid = _setup(client, legend_page=False)
    monkeypatch.setattr("app.api.estimates.draft_takeoff", lambda *a, **k: TakeoffDraft(
        lines=[], cabinets=SOBEYS_L2, supports=SOBEYS_L2_SUPPORTS, finishes=[], questions=[]))
    r = client.post(f"/estimates/{eid}/draft-from-documents").json()
    lines = client.get(f"/estimates/{eid}").json()["lines"]
    assert r["lines_added"] == len(lines) == 8
    pulls = next(l for l in lines if l["description"].startswith("Pull"))
    assert pulls["quantity"] == "13.000" and pulls["unit"] == "EA" and not pulls["reviewed"]
    assert "from cabinet list" in pulls["notes"]
