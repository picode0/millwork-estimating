"""Split a PDF into pages: text, sheet number, and a sub-PDF of chosen pages."""
import re
from dataclasses import dataclass

import pymupdf

# Sheet numbers as architects write them: A800, A2.5, A11.4, MW-01, ID-201, E1.01
SHEET_RE = re.compile(r"^[A-Z]{1,3}-?\d{1,3}(?:\.\d{1,2})?[A-Z]?$")


@dataclass
class PageText:
    page_no: int  # 1-based
    text: str
    sheet_no: str | None
    text_readable: bool = True  # False: the PDF's text layer is garbage, the page needs vision


def _letter_ratio(text: str) -> float:
    stripped = [c for c in text if not c.isspace()]
    if not stripped:
        return 1.0
    return sum(c.isascii() and c.isalnum() for c in stripped) / len(stripped)


def _unshift(text: str, k: int = 29) -> str:
    """Some spec books are exported with subset fonts whose codes sit 29 below ASCII
    ("5RXJK&DUSHQWU\" = "Rough Carpentry"). Shift them back, leaving real
    spaces and line breaks alone."""
    return "".join(chr(ord(c) + k) if 0x03 <= ord(c) <= 0x5F and c not in "\n " else c for c in text)


COMMON_WORDS = re.compile(r"\b(the|and|of|to|shall|be|with|for|in|section|or|all|as|by|on|refer|provide)\b", re.I)


def repair_text(text: str) -> tuple[str, bool]:
    """Return (text, readable). Tries the common font-shift fix before giving up."""
    if len(text.strip()) < 40:
        return text, True
    fixed = _unshift(text)
    if len(COMMON_WORDS.findall(fixed)) >= max(5, 3 * len(COMMON_WORDS.findall(text))):
        return fixed, True
    return text, _letter_ratio(text) >= 0.6


def detect_sheet_no(page: pymupdf.Page) -> str | None:
    """The sheet number is the biggest sheet-shaped text on the page (title block).
    Using font size instead of position works for rotated sheets too."""
    best: tuple[float, str] | None = None
    for block in page.get_text("dict").get("blocks", []):
        for line in block.get("lines", []):
            for span in line.get("spans", []):
                token = span.get("text", "").strip()
                if SHEET_RE.match(token):
                    size = span.get("size", 0)
                    if best is None or size > best[0]:
                        best = (size, token)
    if best and best[0] >= 14:  # ignore small detail callouts when no title block exists
        return best[1]
    return None


def read_pages(pdf_bytes: bytes) -> list[PageText]:
    pages = []
    with pymupdf.open(stream=pdf_bytes, filetype="pdf") as doc:
        for i, page in enumerate(doc):
            text, readable = repair_text(page.get_text())
            pages.append(PageText(i + 1, text, detect_sheet_no(page), readable))
    return pages


def extract_pages(pdf_bytes: bytes, page_numbers: list[int]) -> bytes:
    """A new PDF holding only the given pages (1-based), in order. Sent to the LLM
    so it sees the drawings themselves, not just their text."""
    with pymupdf.open(stream=pdf_bytes, filetype="pdf") as src, pymupdf.open() as out:
        for n in page_numbers:
            out.insert_pdf(src, from_page=n - 1, to_page=n - 1)
        return out.tobytes(garbage=3, deflate=True)
