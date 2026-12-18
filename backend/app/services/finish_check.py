"""Check an estimate's finishes against the drawings' finish legend.

The Sobeys estimate priced "PL1 Sap Walnut 8221-38" and a "PL4 Snow White" desk, while the
drawings define PL1 as Arborite W2001-AW and have no PL4. Same square footage, but a different
product, price and lead time, and a bid that swaps products without saying so can be held to
the specified one. This flags both kinds of mismatch so they are fixed or declared as alternates.
"""
import re
from dataclasses import dataclass

# "PL1: LAMINATE", "QZ-1: RECEPTION COUNTER", "SS1: SOLID SURFACE COUNTER", "PL-606 : ..."
LEGEND_ENTRY = re.compile(r"^\s*([A-Z]{1,4}-?\d{1,3}[A-Z]?)\s*:\s*(.*)$")
# Manufacturer colour/product numbers: W2001-AW, 8221-38, 7223C-58, D515, 6102
PRODUCT_CODE = re.compile(r"\b(?=[A-Z0-9-]*\d{3})[A-Z]{0,2}\d{3,5}[A-Z]?(?:-[A-Z0-9]{1,4})?\b")


def normalize(code: str) -> str:
    return code.replace("-", "").replace(" ", "").upper()


def parse_legend(text: str, max_lines: int = 6) -> dict[str, str]:
    """Finish code -> the legend text under it (company, colour, code...)."""
    legend: dict[str, str] = {}
    lines = text.splitlines()
    for i, line in enumerate(lines):
        m = LEGEND_ENTRY.match(line)
        if not m:
            continue
        body = [m.group(2).strip()]
        for nxt in lines[i + 1:i + 1 + max_lines]:
            # Stop at a blank line, the next entry, a section heading ("HARDWARE ITEMS:") or a long note.
            if not nxt.strip() or LEGEND_ENTRY.match(nxt) or nxt.strip().endswith(":") or len(nxt.strip()) > 60:
                break
            body.append(nxt.strip())
        legend.setdefault(normalize(m.group(1)), " ".join(b for b in body if b))
    return legend


@dataclass
class FinishIssue:
    line_ref: str
    finish_code: str | None
    problem: str


def check(lines: list[tuple[str, str | None, str]], legend: dict[str, str]) -> list[FinishIssue]:
    """lines: (reference, finish_code, description). Returns one issue per problem found."""
    issues = []
    legend_codes = {normalize(c) for text in legend.values() for c in PRODUCT_CODE.findall(text.upper())}
    for ref, code, desc in lines:
        if not code:
            continue
        key = normalize(code)
        if key not in legend:
            known = ", ".join(sorted(legend)) or "none found"
            issues.append(FinishIssue(ref, code, f"{code} is not in the drawings' finish legend ({known})"))
            continue
        named = PRODUCT_CODE.findall((desc or "").upper())
        foreign = sorted({c for c in named if normalize(c) not in legend_codes})
        if foreign:
            issues.append(FinishIssue(
                ref, code,
                f"names product {', '.join(foreign)}, but the legend says {code} = {legend[key]}"))
    return issues
