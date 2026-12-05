# services/tender_service.py

import logging

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.tender import Tender
from models.schemas import TenderCreate, TenderRef, TenderUpdate
from pipeline.rag_pipeline import RagPipeline
from services.storage_purge import StoragePurger

logger = logging.getLogger(__name__)


class TenderService:
    def __init__(self, db: AsyncSession, rag_pipeline: RagPipeline | None = None) -> None:
        self._db = db
        self._rag = rag_pipeline

    async def create(self, payload: TenderCreate) -> Tender:
        tender = Tender(
            title=payload.title,
            description=payload.description,
            comment=payload.comment,
        )
        self._db.add(tender)
        await self._db.flush()
        await self._db.refresh(tender)
        return tender

    async def list_all(self) -> list[Tender]:
        result = await self._db.execute(
            select(Tender).order_by(Tender.id.desc())
        )
        return list(result.scalars().all())

    async def list_identities(self, limit: int = 50) -> list[TenderRef]:
        """
        Identités (id + titre) des appels d'offres, sans charger leur contenu ni leurs fichiers.

        Destiné au contexte de décision du chat conversationnel. `limit` borne la liste pour
        éviter un prompt démesuré si le volume d'AO devient important.
        """
        result = await self._db.execute(
            select(Tender.id, Tender.title).order_by(Tender.id.desc()).limit(limit)
        )
        return [TenderRef(id=tender_id, title=title) for tender_id, title in result.all()]

    async def get_by_id(self, tender_id: str) -> Tender:
        tender = await self._db.get(Tender, tender_id)
        if not tender:
            raise HTTPException(
                status.HTTP_404_NOT_FOUND,
                f"Appel d'offre '{tender_id}' introuvable.",
            )
        return tender

    async def update(self, tender_id: str, payload: TenderUpdate) -> Tender:
        tender = await self.get_by_id(tender_id)
        for field, value in payload.model_dump(exclude_unset=True).items():
            setattr(tender, field, value)
        await self._db.flush()
        await self._db.refresh(tender)
        return tender

    async def delete(self, tender_id: str) -> None:
        """
        Supprime un appel d'offre et les artefacts de tous ses fichiers.

        La cascade (ORM `delete-orphan` + `ON DELETE CASCADE`) ne couvre que Postgres : sans
        cette purge explicite, chaque fichier laisserait son objet MinIO et ses vecteurs
        Qdrant orphelins, personne ne passant par FileService.delete() sur ce chemin.

        Purge best-effort fichier par fichier : un échec Qdrant ou MinIO est logué puis ignoré
        — il ne doit bloquer ni les fichiers suivants, ni la suppression de l'appel d'offre.
        """
        tender = await self.get_by_id(tender_id)

        # `Tender.files` est chargé en selectin par get_by_id : pas de requête supplémentaire.
        # StoragePurger instancie les clients MinIO, on ne le construit donc que s'il y a
        # effectivement quelque chose à purger.
        if tender.files:
            purger = StoragePurger(self._rag)
            for tender_file in tender.files:
                await purger.purge_all(tender_file)
            logger.info(
                "Purge des artefacts de %d fichier(s) terminée avant suppression du tender %s",
                len(tender.files), tender_id,
            )

        await self._db.delete(tender)