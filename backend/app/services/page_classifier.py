"""Score how likely a page is to contain millwork scope.

Bid sets are 40 to 350 pages and millwork is usually on a handful of them
(Sobeys: 3 of ~90; Fernie: spread over plans, elevations and the spec book).
A cheap keyword score finds the candidates; the estimator confirms or overrides,
and only the confirmed pages go to the LLM, which keeps cost and noise down.
"""
import re
from dataclasses import dataclass

# (pattern, weight, label). Counts are capped so one busy legend can't dominate.
SIGNALS: list[tuple[re.Pattern, float, str]] = [
    (re.compile(r"\bMILLWORK\b", re.I), 3.0, "millwork"),
    (re.compile(r"\bCASEWORK\b|\bCABINET(?:S|RY)?\b", re.I), 1.5, "cabinets"),
    (re.compile(r"\b06\s?4[01]\s?(?:00|10|13|16|23)\b|\b064[01]0\b|\b06\s?200\b|\bFINISH CARPENTRY\b|ARCHITECTURAL WOODWORK", re.I), 4.0, "spec section 06 40 00"),
    (re.compile(r"\bPLASTIC LAMINATE\b|\bP\.?LAM\b|\bHPL\b|\bTFL\b|\bMELAMINE\b", re.I), 1.5, "laminate"),
    (re.compile(r"\bPL-?\d{1,3}\b"), 1.0, "laminate finish codes"),
    (re.compile(r"\bSOLID SURFACE\b|\bQUARTZ\b|\bCORIAN\b|\bCOUNTERTOPS?\b|\bCOUNTER TOP\b", re.I), 1.5, "countertops"),
    (re.compile(r"\bVENEER\b|\bEDGE ?BAND(?:ING)?\b|\bFLUTED\b", re.I), 1.0, "veneer / edgebanding"),
    (re.compile(r"\bHINGES?\b|\bDRAWER\b|\bSLIDES?\b|\bPULLS?\b|\bCAM LOCK\b|\bGROMMET\b", re.I), 1.0, "hardware"),
    (re.compile(r"\bBLUM\b|\bRICHELIEU\b|\bHAFELE\b|\bHÄFELE\b|\bKOLOSSUS\b|\bTRIADE\b", re.I), 2.0, "hardware brands"),
    (re.compile(r"\bVANITY\b|\bRECEPTION DESK\b|\bKITCHENETTE\b|\bSHELV(?:ES|ING)\b|\bTOE ?KICK\b|\bGABLES?\b|\bFILLERS?\b", re.I), 1.0, "millwork items"),
    (re.compile(r"\bWALL DADO\b|\bDADO\b|\bFASCIA\b|\bCHAIR RAIL\b|\bBUMPER\b|\bCORNER GUARD\b", re.I), 1.5, "wall protection / fascia"),
]

# Sheets from other disciplines rarely carry millwork scope.
OTHER_DISCIPLINE = re.compile(r"^(E|M|P|S|FP|C|L)-?\d", re.I)
CAP_PER_SIGNAL = 6


@dataclass
class PageScore:
    score: float
    reasons: list[str]


def score_page(text: str, sheet_no: str | None = None) -> PageScore:
    score = 0.0
    reasons = []
    for pattern, weight, label in SIGNALS:
        n = len(pattern.findall(text))
        if n:
            score += weight * min(n, CAP_PER_SIGNAL)
            reasons.append(f"{label} x{n}")
    if sheet_no and OTHER_DISCIPLINE.match(sheet_no):
        score *= 0.3
        reasons.append(f"other discipline sheet {sheet_no}")
    # A sheet whose title says MILLWORK is almost certainly in scope.
    if re.search(r"^\s*MILLWORK\s*$", text, re.M):
        score += 10
        reasons.append("sheet titled MILLWORK")
    return PageScore(round(score, 1), reasons)


def pick_millwork_pages(scores: list[float], min_score: float = 12.0, top_share: float = 0.30) -> list[bool]:
    """A page is a candidate when it clears an absolute floor and is within reach
    of the best page in the set. Tuned on the Sobeys and Fernie sets (see evals/)."""
    if not scores:
        return []
    best = max(scores)
    return [s >= min_score and s >= best * top_share for s in scores]


SPEC_SECTION = re.compile(r"Section\s+(\d{5}|\d{2}\s\d{2}\s\d{2})")


def spec_section(text: str) -> str | None:
    """Section number from a spec page header, e.g. 06200 or 06 40 00."""
    m = SPEC_SECTION.search(text[:600])
    return m.group(1) if m else None


def pick_with_sections(texts: list[str], scores: list[float]) -> list[bool]:
    """Like pick_millwork_pages, but in a spec book a section is all or nothing:
    if any page of section 06200 is picked, pick the whole section."""
    picks = pick_millwork_pages(scores)
    sections = [spec_section(t) for t in texts]
    wanted = {s for s, p in zip(sections, picks) if p and s}
    return [p or (s in wanted) for p, s in zip(picks, sections)]
