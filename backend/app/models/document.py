"""Uploaded bid documents and their pages.

Documents are never overwritten: an addendum or a revised set is a new Document
with a higher revision, so change orders can compare revision N with N-1.
"""
from datetime import datetime
from enum import StrEnum

from sqlalchemy import Boolean, DateTime, Enum, Float, ForeignKey, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


class DocumentKind(StrEnum):
    DRAWINGS = "drawings"
    SPECIFICATION = "specification"
    ADDENDUM = "addendum"
    CHANGE_NOTICE = "change_notice"   # PCN / CCN / site instruction
    RFI = "rfi"
    SHOP_DRAWING = "shop_drawing"
    PRODUCT_DATA = "product_data"
    OTHER = "other"


class Document(Base):
    __tablename__ = "document"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("project.id"), index=True)
    filename: Mapped[str] = mapped_column(String(300))
    kind: Mapped[DocumentKind] = mapped_column(Enum(DocumentKind, native_enum=False, length=32))
    revision: Mapped[int] = mapped_column(Integer, default=0)
    file_key: Mapped[str] = mapped_column(String(500))  # path in file storage, never the bytes
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    page_count: Mapped[int] = mapped_column(Integer, default=0)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    pages: Mapped[list["DocPage"]] = relationship(
        back_populates="document", cascade="all, delete-orphan", order_by="DocPage.page_no"
    )


class DocPage(Base):
    """One page of a document, with its text and how likely it is to contain millwork."""

    __tablename__ = "doc_page"
    __table_args__ = (UniqueConstraint("document_id", "page_no", name="uq_doc_page"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("document.id"), index=True)
    page_no: Mapped[int] = mapped_column(Integer)  # 1-based, as people say "P.8"
    sheet_no: Mapped[str | None] = mapped_column(String(32))  # e.g. A800, A2.5, MW-01
    text: Mapped[str] = mapped_column(Text, default="")
    millwork_score: Mapped[float] = mapped_column(Float, default=0.0)
    is_millwork: Mapped[bool] = mapped_column(Boolean, default=False)
    score_reasons: Mapped[str | None] = mapped_column(Text)  # why the classifier picked it
    user_override: Mapped[bool | None] = mapped_column(Boolean)  # estimator says yes/no

    document: Mapped[Document] = relationship(back_populates="pages")
