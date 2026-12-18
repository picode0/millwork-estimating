"""Small synthetic PDFs so tests never need client drawings."""
import pymupdf


def make_pdf(pages: list[tuple[str, str | None]]) -> bytes:
    """pages: (body text, sheet number drawn large like a title block)."""
    doc = pymupdf.open()
    for body, sheet in pages:
        page = doc.new_page(width=1224, height=792)
        page.insert_text((40, 60), body, fontsize=9)
        if sheet:
            page.insert_text((1080, 760), sheet, fontsize=28)
    data = doc.tobytes()
    doc.close()
    return data


MILLWORK_SHEET = """MILLWORK
RECEPTION DESK - FRONT ELEVATION
PL1 PLASTIC LAMINATE ARBORITE W2001-AW   PL2 METALLIC LAMINATE BASE
SS1 SOLID SURFACE COUNTER CORIAN   QZ1 QUARTZ COUNTERTOP
HARDWARE: HINGE RICHELIEU CLIP TOP BLUMOTION 71B359180
DRAWER SLIDE BLUM MOVENTO 766H5000S  PULL RICHELIEU BP8160128195
CABINET LOCK, GROMMET, ADJUSTABLE SHELVES, TOE KICK, FILLER AS REQUIRED
ALL MILLWORK TO BE SHOP FINISHED. MILLWORK BACKING BY GC. CABINET INTERIORS WHITE MELAMINE."""

FLOOR_PLAN = "LEVEL 1 FLOOR PLAN\nPARTITION TYPES\nDOOR SCHEDULE\nGYPSUM BOARD\nRESILIENT FLOORING"
ELECTRICAL = "LIGHTING PLAN\nPANEL SCHEDULE\nRECEPTACLE AT MILLWORK\nCIRCUIT 12"
