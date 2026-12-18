from app.services.page_classifier import pick_with_sections, score_page, spec_section
from app.services.pdf_pages import _unshift, detect_sheet_no, extract_pages, read_pages, repair_text
from tests.pdf_fixtures import ELECTRICAL, FLOOR_PLAN, MILLWORK_SHEET, make_pdf

import pymupdf


def test_millwork_sheet_scores_far_above_others():
    mw = score_page(MILLWORK_SHEET, "A800").score
    plan = score_page(FLOOR_PLAN, "A101").score
    elec = score_page(ELECTRICAL, "E2.01").score
    assert mw > 30 and plan < 5 and elec < 5


def test_other_discipline_is_discounted():
    assert score_page(MILLWORK_SHEET, "E1.01").score < score_page(MILLWORK_SHEET, "A800").score / 2


def test_read_pages_finds_sheet_numbers_and_picks():
    pdf = make_pdf([(FLOOR_PLAN, "A101"), (MILLWORK_SHEET, "A800"), (ELECTRICAL, "E2.01")])
    pages = read_pages(pdf)
    assert [p.sheet_no for p in pages] == ["A101", "A800", "E2.01"]
    picks = pick_with_sections([p.text for p in pages], [score_page(p.text, p.sheet_no).score for p in pages])
    assert picks == [False, True, False]


def test_extract_pages_keeps_only_chosen_pages():
    pdf = make_pdf([(FLOOR_PLAN, "A101"), (MILLWORK_SHEET, "A800"), (ELECTRICAL, "E2.01")])
    sub = extract_pages(pdf, [2])
    with pymupdf.open(stream=sub, filetype="pdf") as d:
        assert d.page_count == 1 and "RECEPTION DESK" in d[0].get_text()


def test_shifted_spec_text_is_repaired():
    original = "Finish Carpentry Section 06200. The Contractor shall provide all millwork and the trim as shown on drawings for the work."
    garbled = "".join(chr(ord(c) - 29) if 0x20 < ord(c) <= 0x7C else ("\x03" if c == " " else c) for c in original)
    fixed, readable = repair_text(garbled)
    assert readable and "Finish Carpentry" in fixed


def test_unreadable_text_is_flagged():
    _, readable = repair_text(">ŽďůĂǁ ZĞĂů \x1cƐƚĂƚĞ /ŶƚĞƌŝŽƌ &ŝŶŝƐŚĞƐ ^ĐŚĞĚƵůĞ W>ϳϱ >ĂŵŝŶĂƚĞ ĂƌďŽƌŝƚĞ")
    assert not readable


def test_spec_section_is_picked_whole():
    head = "LOBLAW PROPERTIES LIMITED Finish Carpentry\nSection 06200\nPage {} of 3\n"
    texts = [
        head.format(1) + "PART 1 GENERAL. Related work.",
        head.format(2) + "PLASTIC LAMINATE HPL. MELAMINE. CABINETS. COUNTERTOPS. VENEER. MILLWORK MILLWORK. " * 2,
        head.format(3) + "Installation. Clean up.",
        "LOBLAW Section 09250 Metal Stud System. Gypsum board.",
    ]
    scores = [score_page(t).score for t in texts]
    assert pick_with_sections(texts, scores) == [True, True, True, False]
    assert spec_section(texts[0]) == "06200"
