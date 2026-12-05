# models/tender_file.py

import uuid

from datetime import datetime

from sqlalchemy import String, ForeignKey, DateTime, Enum as SAEnum, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from core.database import Base


class TenderFile(Base):
    __tablename__ = "tender_files"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    tender_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tenders.id", ondelete="CASCADE"), nullable=False
    )
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(100), nullable=False)
    size_bytes: Mapped[int] = mapped_column(nullable=False)
    object_key: Mapped[str] = mapped_column(String(500), nullable=False)  # chemin dans MinIO

    # Statut du traitement RAG (Qdrant), découplé du stockage Postgres/MinIO :
    #   pending      -> ligne créée, ingestion RAG pas encore terminée
    #   indexed      -> chunks indexés dans Qdrant avec succès
    #   index_failed -> l'ingestion RAG a échoué ; le fichier reste consultable
    status: Mapped[str] = mapped_column(
        SAEnum("pending", "indexed", "index_failed", name="tender_file_status"),
        default="pending",
        nullable=False,
    )

    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    tender = relationship("Tender", back_populates="files")