# services/storage_purge.py

import asyncio
import logging

from core.config import get_settings
from core.minio_client import get_minio_client
from models.tender_file import TenderFile
from pipeline.rag_pipeline import SupportsRagIngest

logger = logging.getLogger(__name__)
settings = get_settings()


class StoragePurger:
    """
    Purge les artefacts d'un document stockés hors Postgres : vecteurs Qdrant et objet MinIO.

    Module dédié plutôt que méthodes de FileService : TenderService doit purger les fichiers
    d'un appel d'offre avant la cascade, or FileService importe déjà TenderService (contrôle
    d'existence du tender à l'upload) — l'inverse formerait un cycle d'import.

    Aucune notion de session Postgres ici : l'appelant reste maître de la suppression des
    lignes (explicite pour un fichier seul, par cascade pour un appel d'offre).
    """

    def __init__(self, rag_pipeline: SupportsRagIngest | None = None) -> None:
        self._rag = rag_pipeline
        self._minio = get_minio_client()

    async def purge_rag(self, document_id: str) -> None:
        """Purge best-effort des chunks Qdrant d'un document — n'interrompt jamais l'appelant."""
        if self._rag is None:
            logger.warning(
                "RagPipeline indisponible : purge Qdrant ignorée pour document %s "
                "(chunks éventuellement orphelins)", document_id,
            )
            return
        try:
            await self._rag.delete_document(document_id)
        except Exception:
            logger.exception(
                "Échec de la purge Qdrant pour document %s — suppression poursuivie",
                document_id,
            )

    async def purge_minio(self, tender_file: TenderFile) -> None:
        """Retire l'objet MinIO. Lève si MinIO est indisponible : purge stricte, à la charge
        de l'appelant de décider s'il tolère l'échec (voir purge_all)."""
        await asyncio.to_thread(
            self._minio.remove_object, settings.MINIO_BUCKET_NAME, tender_file.object_key
        )

    async def purge_all(self, tender_file: TenderFile) -> None:
        """
        Purge Qdrant puis MinIO en best-effort intégral : ne lève jamais.

        Destinée aux chemins où l'échec d'une purge ne doit pas bloquer une suppression plus
        large (cascade d'un appel d'offre). Compromis assumé, différent de FileService.delete()
        : ici la ligne Postgres disparaît quoi qu'il arrive, donc un échec MinIO laisse un
        objet orphelin définitif — on préfère ça à un appel d'offre impossible à supprimer.
        """
        await self.purge_rag(tender_file.id)
        try:
            await self.purge_minio(tender_file)
        except Exception:
            logger.exception(
                "Échec de la purge MinIO pour l'objet '%s' (document %s) — suppression poursuivie",
                tender_file.object_key, tender_file.id,
            )
