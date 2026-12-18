"""Draft takeoff lines from millwork pages with Claude.

The pages go to Claude as a PDF (so it sees the drawings, legends and tables,
including pages whose text layer is unreadable) plus our estimating rules.
Claude returns structured JSON that matches TakeoffDraft; nothing it returns is
final: every line is saved as an unreviewed draft with its source sheet and a
confidence score for the estimator to check.
"""
import base64
from decimal import Decimal
from typing import Literal

import anthropic
from pydantic import BaseModel, Field

from app.config import settings
from app.services.cabinets import DraftCabinet, DraftSupport

MODEL = "claude-opus-5-5"


class DraftLine(BaseModel):
    area: str = Field(description="Where it goes, e.g. 'Reception desk', 'Level 1 kitchenette', 'Customer service'")
    kind: Literal["material", "unit_rate", "subcontract", "other"]
    category: Literal[
        "sheet_goods", "laminate", "veneer", "solid_wood", "solid_surface", "quartz", "stainless",
        "edgebanding", "hardware", "finish", "trim", "assembly", "other",
    ]
    finish_code: str | None = Field(description="Finish or material code from the drawings, e.g. PL1, PL-606, SS1, QZ-1")
    description: str
    quantity: float | None = Field(description="Quantity if it can be read or measured from the drawings, else null")
    unit: Literal["EA", "LF", "SF", "SHEET", "BF", "BOX", "GAL", "PAIR", "LS"] | None
    source_sheet: str = Field(description="Sheet number and detail, e.g. 'A800 detail 02'")
    source_page: int = Field(description="1-based page number within the PDF you were given")
    confidence: float = Field(description="0 to 1: how sure you are of this line and its quantity")
    notes: str | None = Field(description="How the quantity was derived, or what needs checking")


class TakeoffDraft(BaseModel):
    lines: list[DraftLine]
    cabinets: list[DraftCabinet] = Field(default_factory=list, description=(
        "Every cabinet, open opening and flat panel, one entry each. The program computes laminate, "
        "carcass sheets, hinges, slides, pulls and bins from these, so do not also list those as lines"))
    supports: list[DraftSupport] = Field(default_factory=list, description=(
        "One entry per bracketed counter run and per floating shelf"))
    finishes: list[str] = Field(description="Every finish/material code defined in the legends, with its description")
    questions: list[str] = Field(description="Ambiguities the estimator should resolve or send as an RFI")


SYSTEM_PROMPT = """You are a millwork estimator's assistant. You read architectural drawings and
specifications and draft a material takeoff for a millwork subcontractor.

Rules:
- Describe casework as a cabinet list, not as material lines: one entry per cabinet with its width
  from the dimension strings, doors, drawers, bin pull-outs and finished ends. Appliances (dishwasher,
  fridge) are not cabinets, but an open appliance opening (microwave tower) is type "open", and a
  bulkhead or filler panel is type "panel". The program turns the list into laminate, carcass sheets
  and door/drawer hardware using the company's rules.
- Use lines for everything else: countertops (measure SF), solid surface and quartz, veneer
  cladding, specialty items, and hardware that is not per door or drawer (locks, grommets).
- List each bracketed counter run and each floating shelf under supports, with the brackets shown.
- Only include millwork scope: cabinets, countertops, desks, shelving, panelling, wall dado and
  protection, fascia, trims, fillers and gables, and the hardware for them. Skip items marked
  "by others", "N.I.C.", "existing to remain", or supplied by the owner. Notes saying the G.C.
  supplies millwork hardware still count as our scope (we supply it as the G.C.'s sub).
- One line per material or item per area. Put the finish code exactly as the legend writes it.
- Hardware: use the part numbers from the hardware list in the finishes list.
- Quantities: count what you can see. For lengths and areas, measure from dimensions and show the
  arithmetic in notes. If a quantity can't be determined, leave it null; never guess silently.
- Do not price anything. Prices come from the estimator.
- Cite the sheet and detail for every line. Confidence below 0.6 means the estimator must check it.
- List anything ambiguous or contradictory as a question.
"""


def build_messages(pdf_bytes: bytes, page_labels: list[str], estimating_rules: str | None) -> list[dict]:
    intro = "These pages were selected from the bid documents as millwork scope:\n" + "\n".join(
        f"- PDF page {i + 1}: {label}" for i, label in enumerate(page_labels)
    )
    if estimating_rules:
        intro += f"\n\nOur estimating rules:\n{estimating_rules}"
    intro += "\n\nDraft the millwork takeoff."
    return [{
        "role": "user",
        "content": [
            {
                "type": "document",
                "source": {"type": "base64", "media_type": "application/pdf",
                           "data": base64.standard_b64encode(pdf_bytes).decode()},
            },
            {"type": "text", "text": intro},
        ],
    }]


class ExtractionError(RuntimeError):
    pass


def draft_takeoff(
    pdf_bytes: bytes,
    page_labels: list[str],
    estimating_rules: str | None = None,
    client: anthropic.Anthropic | None = None,
) -> TakeoffDraft:
    """One Claude call: selected pages in, validated TakeoffDraft out."""
    client = client or anthropic.Anthropic(api_key=settings.anthropic_api_key or None)
    # Streaming avoids HTTP timeouts on long takeoffs; fallbacks keep a declined
    # request from failing outright.
    try:
        message = _call(client, pdf_bytes, page_labels, estimating_rules)
    except TypeError as e:
        if "authentication" not in str(e).lower():
            raise
        # The SDK raises this TypeError when no credentials are configured.
        raise ExtractionError(
            "No Claude credentials. Run `ant auth login`, or set ANTHROPIC_API_KEY in .env."
        ) from e
    except anthropic.AuthenticationError as e:
        raise ExtractionError("Claude rejected the API key. Check ANTHROPIC_API_KEY in .env.") from e
    except anthropic.RateLimitError as e:
        raise ExtractionError("Claude rate limit reached. Try again in a minute.") from e
    except anthropic.APIConnectionError as e:
        raise ExtractionError("Could not reach the Claude API. Check the internet connection.") from e
    except anthropic.APIStatusError as e:
        raise ExtractionError(f"Claude API error {e.status_code}: {e.message}") from e

    if message.stop_reason == "refusal":
        raise ExtractionError("Claude declined this request; check the pages sent.")
    if message.stop_reason == "max_tokens":
        raise ExtractionError("The takeoff was too long for one request; send fewer pages at a time.")
    text = "".join(block.text for block in message.content if block.type == "text")
    return TakeoffDraft.model_validate_json(text)


def _call(client, pdf_bytes: bytes, page_labels: list[str], estimating_rules: str | None):
    with client.beta.messages.stream(
        model=MODEL,
        max_tokens=64000,
        system=SYSTEM_PROMPT,
        messages=build_messages(pdf_bytes, page_labels, estimating_rules),
        output_config={"effort": "high"},
        output_format=TakeoffDraft,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
    ) as stream:
        return stream.get_final_message()


def to_decimal(value: float | None) -> Decimal | None:
    return None if value is None else Decimal(str(value))
