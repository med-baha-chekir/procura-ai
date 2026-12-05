# models/tender.py

import uuid

from sqlalchemy import String, Text, Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship

from core.database import Base


class Tender(Base):
    __tablename__ = "tenders"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4())
    )

    title: Mapped[str] = mapped_column(
        String(200),
        nullable=False
    )

    description: Mapped[str] = mapped_column(
        Text,
        nullable=False
    )

    status: Mapped[str] = mapped_column(
        SAEnum(
            "en_cours",
            "actif",
            "acheve",
            name="tender_status"
        ),
        default="en_cours",
        nullable=False,
    )

    comment: Mapped[str | None] = mapped_column(
        Text,
        nullable=True
    )

    # Relation avec les fichiers associés
    files = relationship(
        "TenderFile",
        back_populates="tender",
        cascade="all, delete-orphan",
        lazy="selectin"
    )