"""Bid document (quotation) as a PDF.

The bid shows scope by area, the base bid total, priced alternates, and inclusions and
exclusions. Line prices stay internal: the GC sees the total, as on RAPI's past quotes.
Built with PyMuPDF's Story (HTML in, paginated PDF out), so it needs no extra library.
"""
import html
import io
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

import pymupdf

PAGE = pymupdf.paper_rect("letter")
MARGIN = 54  # 0.75 in

CSS = """
* { font-family: sans-serif; font-size: 10pt; }
h1 { font-size: 18pt; margin: 0 0 2pt 0; }
h2 { font-size: 12pt; margin: 14pt 0 4pt 0; border-bottom: 1px solid #999; }
.muted { color: #555; }
table { border-collapse: collapse; width: 100%; }
td, th { padding: 3pt 4pt; vertical-align: top; text-align: left; }
th { border-bottom: 1px solid #999; }
.num { text-align: right; }
.total td { font-weight: bold; font-size: 12pt; border-top: 2px solid #000; }
ul { margin: 0 0 0 14pt; padding: 0; }
li { margin: 0 0 2pt 0; }
"""


@dataclass
class BidArea:
    name: str
    items: list[str]
    price: Decimal | None = None  # only printed when show_area_prices is on


@dataclass
class BidData:
    company: str
    project: str
    to: str | None
    address: str | None
    quote_no: str
    areas: list[BidArea]
    bid_total: Decimal
    alternates: dict[str, Decimal] = field(default_factory=dict)
    inclusions: list[str] = field(default_factory=list)
    exclusions: list[str] = field(default_factory=list)
    valid_days: int = 30
    tax_note: str = "Prices in CAD, GST extra."
    issued: date = field(default_factory=date.today)


def money(v: Decimal) -> str:
    sign = "-" if v < 0 else ""
    return f"{sign}${abs(v):,.2f}"


def _e(s: str | None) -> str:
    return html.escape(s or "")


def render_html(b: BidData, show_area_prices: bool = False) -> str:
    parts = [
        f"<h1>{_e(b.company)}</h1><p class='muted'>Millwork quotation</p>",
        "<table>",
        f"<tr><td><b>Project</b></td><td>{_e(b.project)}</td><td><b>Quote no.</b></td><td>{_e(b.quote_no)}</td></tr>",
        f"<tr><td><b>To</b></td><td>{_e(b.to) or '-'}</td><td><b>Date</b></td><td>{b.issued:%B %d, %Y}</td></tr>",
    ]
    if b.address:
        parts.append(f"<tr><td><b>Address</b></td><td colspan='3'>{_e(b.address)}</td></tr>")
    parts.append("</table>")

    parts.append("<h2>Scope of work</h2><table>")
    for a in b.areas:
        price = f"<td class='num'>{money(a.price)}</td>" if show_area_prices and a.price is not None else "<td></td>"
        items = "".join(f"<li>{_e(i)}</li>" for i in a.items)
        parts.append(f"<tr><td><b>{_e(a.name)}</b><ul>{items}</ul></td>{price}</tr>")
    parts.append(f"<tr class='total'><td>Base bid</td><td class='num'>{money(b.bid_total)}</td></tr></table>")
    parts.append(f"<p class='muted'>{_e(b.tax_note)}</p>")

    if b.alternates:
        parts.append("<h2>Alternates</h2><table><tr><th>Alternate</th><th class='num'>Add / (deduct)</th></tr>")
        for name, price in b.alternates.items():
            parts.append(f"<tr><td>{_e(name)}</td><td class='num'>{money(price)}</td></tr>")
        parts.append("</table>")
    for title, items in (("Inclusions", b.inclusions), ("Exclusions and clarifications", b.exclusions)):
        if items:
            parts.append(f"<h2>{title}</h2><ul>" + "".join(f"<li>{_e(i)}</li>" for i in items) + "</ul>")

    parts.append(f"<h2>Acceptance</h2><p>This quotation is valid for {b.valid_days} days from the date above.</p>"
                 "<p>&nbsp;</p><table><tr><td>______________________________<br/>Authorized signature</td>"
                 "<td>______________________________<br/>Accepted by (name, date)</td></tr></table>")
    return "".join(parts)


def render_pdf(b: BidData, show_area_prices: bool = False) -> bytes:
    story = pymupdf.Story(html=render_html(b, show_area_prices), user_css=CSS)
    out = io.BytesIO()
    writer = pymupdf.DocumentWriter(out)
    where = PAGE + (MARGIN, MARGIN, -MARGIN, -MARGIN)
    more = True
    while more:
        dev = writer.begin_page(PAGE)
        more, _ = story.place(where)
        story.draw(dev)
        writer.end_page()
    writer.close()
    return out.getvalue()


def split_items(text: str | None) -> list[str]:
    return [s.strip(" -*\t") for s in (text or "").splitlines() if s.strip(" -*\t")]
