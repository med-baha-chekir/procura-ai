# services/file_service.py

import asyncio
import io
import logging
from pathlib import Path

from fastapi import HTTPException, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from core.config import get_settings
from core.minio_client import get_minio_client, get_minio_public_client
from models.tender_file import TenderFile
from pipeline.rag_pipeline import SupportsRagIngest
from services.storage_purge import StoragePurger
from services.tender_service import TenderService
from utils.tempfiles import write_temp_file
from utils.uploads import read_validated_upload

logger = logging.getLogger(__name__)
settings = get_settings()


class FileService:
    def __init__(self, db: AsyncSession, rag_pipeline: SupportsRagIngest | None = None) -> None:
        self._db = db
        self._rag = rag_pipeline
        self._minio = get_minio_client()
        self._minio_public = get_minio_public_client()
        self._purger = StoragePurger(rag_pipeline)

    async def upload(self, tender_id: str, file: UploadFile) -> TenderFile:
        """
        Orchestre l'ajout d'un document à un appel d'offre à travers les 3 systèmes :
        Postgres (métadonnées) -> MinIO (fichier brut) -> RAG/Qdrant (vecteurs).

        Cohérence : l'indexation RAG est best-effort et découplée. Si elle échoue,
        le fichier reste consultable (status=index_failed) — pas de rollback MinIO/Postgres.
        """
        await TenderService(self._db).get_by_id(tender_id)

        # Validation type + taille (bornée, avant tout chargement complet en mémoire).
        contents = await read_validated_upload(file, settings.MAX_UPLOAD_SIZE_MB)
        filename = file.filename or "fichier_sans_nom"
        extension = Path(filename).suffix.lower()

        # 1. Postgres : insertion des métadonnées (status=pending par défaut)
        tender_file = TenderFile(
            tender_id=tender_id,
            filename=filename,
            content_type=file.content_type or "application/octet-stream",
            size_bytes=len(contents),
            object_key="",
        )
        self._db.add(tender_file)
        await self._db.flush()

        object_key = f"{tender_id}/{tender_file.id}_{tender_file.filename}"
        tender_file.object_key = object_key

        # 2. MinIO : upload du fichier brut (appel bloquant -> threadpool)
        await asyncio.to_thread(
            self._minio.put_object,
            settings.MINIO_BUCKET_NAME,
            object_key,
            io.BytesIO(contents),
            len(contents),
            content_type=tender_file.content_type,
        )
        logger.info(
            "Fichier '%s' (%d octets) uploadé dans MinIO (key=%s, tender=%s)",
            filename, len(contents), object_key, tender_id,
        )

        # 3. RAG/Qdrant : ingestion best-effort, sans rollback des étapes 1 et 2
        await self._ingest_rag(tender_file, filename, extension, contents)

        await self._db.flush()
        await self._db.refresh(tender_file)
        return tender_file

    async def _ingest_rag(
        self, tender_file: TenderFile, filename: str, extension: str, contents: bytes
    ) -> None:
        """Ingère le document dans Qdrant et met à jour tender_file.status en conséquence."""
        if self._rag is None:
            logger.warning("RagPipeline indisponible : fichier %s laissé en status=pending", tender_file.id)
            return

        tmp_path: Path | None = None
        try:
            # Le parser Docling lit depuis un chemin sur disque : on matérialise le contenu.
            tmp_path = await write_temp_file(contents, extension)

            await self._rag.ingest_document(
                str(tmp_path),
                filename,
                metadata={"tender_id": tender_file.tender_id, "document_id": tender_file.id},
            )
            tender_file.status = "indexed"
            logger.info("Fichier %s indexé dans Qdrant (tender=%s)", tender_file.id, tender_file.tender_id)
        except Exception:
            tender_file.status = "index_failed"
            logger.exception(
                "Échec de l'ingestion RAG pour le fichier %s (tender=%s) — fichier conservé",
                tender_file.id, tender_file.tender_id,
            )
        finally:
            if tmp_path is not None:
                tmp_path.unlink(missing_ok=True)

    async def delete(self, tender_id: str, file_id: str) -> None:
        """
        Supprime un document des 3 systèmes : Qdrant (best-effort) -> MinIO -> Postgres.

        Symétrique à l'ingestion best-effort de l'upload : la purge des vecteurs Qdrant ne
        doit JAMAIS bloquer la suppression du fichier. Si le pipeline RAG est indisponible ou
        si la purge échoue, on log (logger.exception) et on poursuit MinIO + Postgres. Les
        éventuels chunks orphelins restants sont un compromis assumé face à un Qdrant KO.

        MinIO reste en revanche strict : un échec remonte en erreur et la transaction est
        annulée, donc la ligne Postgres — seul pointeur vers l'objet — survit et l'appelant
        peut retenter. La cascade d'un appel d'offre fait l'arbitrage inverse, voir
        StoragePurger.purge_all().
        """
        tender_file = await self._db.get(TenderFile, file_id)
        if not tender_file or tender_file.tender_id != tender_id:
            raise HTTPException(
                status.HTTP_404_NOT_FOUND, "Fichier introuvable pour cet appel d'offre."
            )

        await self._purger.purge_rag(tender_file.id)
        await self._purger.purge_minio(tender_file)
        await self._db.delete(tender_file)
        logger.info("Document %s supprimé (MinIO + Postgres, tender=%s)", tender_file.id, tender_id)

    async def get_download_url(self, tender_id: str, file_id: str) -> str:
        tender_file = await self._db.get(TenderFile, file_id)
        if not tender_file or tender_file.tender_id != tender_id:
            raise HTTPException(
                status.HTTP_404_NOT_FOUND, "Fichier introuvable pour cet appel d'offre."
            )
        return await asyncio.to_thread(
            self._minio_public.presigned_get_object,
            settings.MINIO_BUCKET_NAME,
            tender_file.object_key,
        )