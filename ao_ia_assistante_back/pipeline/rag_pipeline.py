# pipeline/rag_pipeline.py

import asyncio
import logging
from typing import Protocol

from langchain_classic.retrievers import ContextualCompressionRetriever
from langchain_core.documents import Document

from core.timing import log_duration
from models.schemas import RetrievedChunk
from providers.base.parser import BaseDocumentParser
from providers.base.reranker import BaseReranker
from providers.base.vectorstore import BaseVectorStoreProvider
from services.chunking_service import chunk_documents

logger = logging.getLogger(__name__)


class SupportsRagIngest(Protocol):
    """
    Interface structurelle minimale du pipeline RAG telle que consommée par les services
    de fichiers (FileService, StoragePurger). Ne décrit que les deux méthodes réellement
    appelées : ingestion et purge d'un document.

    But : permettre d'injecter un double de test (typage canard) sans hériter de RagPipeline
    ni de sa lourde chaîne de dépendances (parser, vectorstore, reranker). RagPipeline la
    satisfait nativement.
    """

    async def ingest_document(
        self, file_path: str, filename: str, metadata: dict | None = ...,
    ) -> int:
        ...

    async def delete_document(self, document_id: str) -> None:
        ...


class RagPipeline:
    """Orchestre extraction -> chunking -> indexation, et recherche hybride + reranking."""

    def __init__(
        self,
        parser: BaseDocumentParser,
        vectorstore: BaseVectorStoreProvider,
        reranker: BaseReranker,
        chunk_size: int,
        chunk_overlap: int,
        retrieval_top_k: int,
    ) -> None:
        self._parser = parser
        self._vectorstore = vectorstore
        self._reranker = reranker
        self._chunk_size = chunk_size
        self._chunk_overlap = chunk_overlap
        self._retrieval_top_k = retrieval_top_k

    async def ingest_document(
        self,
        file_path: str,
        filename: str,
        metadata: dict | None = None,
    ) -> int:
        """
        Extrait, découpe et indexe un document.

        Args:
            file_path: Chemin du fichier temporaire à traiter.
            filename: Nom de fichier d'origine (conservé en metadata `source`).
            metadata: Metadata supplémentaire attaché au payload de chaque chunk Qdrant
                (ex. `tender_id`, `document_id`). Un `chunk_index` séquentiel est ajouté
                automatiquement à chaque chunk.

        Returns:
            Nombre de chunks indexés.

        Raises:
            ValueError: Format non supporté ou fichier introuvable (levée par le parser).
            RuntimeError: Échec d'extraction, contenu vide, ou échec d'indexation.
            FileExistsError: Un document de même nom est déjà indexé.
        """
        logger.info("Ingestion démarrée pour '%s'", filename)
        document_id = (metadata or {}).get("document_id")
        if document_id and await self._vectorstore.document_exists(document_id):
            raise FileExistsError(
                f"Le document '{document_id}' est déjà indexé. Supprimez-le d'abord si vous voulez le ré-ingérer."
            )

        documents = await asyncio.to_thread(self._parser.load, file_path)
        for document in documents:
            document.metadata["source"] = filename

        chunks = await asyncio.to_thread(
            chunk_documents, documents, self._chunk_size, self._chunk_overlap
        )
        if not chunks:
            raise RuntimeError(f"Aucun chunk produit pour le fichier '{filename}'.")

        extra = metadata or {}
        for index, chunk in enumerate(chunks):
            chunk.metadata.update(extra)
            chunk.metadata["source"] = filename
            chunk.metadata["chunk_index"] = index

        chunks_indexed = await self._vectorstore.add_documents(chunks)
        logger.info("Ingestion terminée pour '%s' : %d chunk(s) indexé(s)", filename, chunks_indexed)
        return chunks_indexed

    async def delete_document(self, document_id: str) -> None:
        """Purge de Qdrant tous les chunks d'un document (par document_id)."""
        logger.info("Purge Qdrant demandée pour document_id=%s", document_id)
        await self._vectorstore.delete_documents(document_id)

    async def vectorstore_health_check(self) -> bool:
        """Vérifie que la base vectorielle Qdrant est joignable."""
        return await self._vectorstore.health_check()

    async def search(self, query: str, tender_id: str | None = None) -> list[RetrievedChunk]:
        """
        Recherche hybride (dense + sparse, fusion RRF Qdrant) suivie d'un reranking cross-encoder.

        Args:
            query: Question de l'utilisateur.
            tender_id: Si fourni, restreint la recherche aux chunks de cet appel d'offre
                (filtre payload Qdrant). None = recherche sur tout le corpus (comportement d'origine).

        Returns:
            Chunks pertinents, triés par score de reranking décroissant.
        """
        logger.info("Recherche : '%s' (tender_id=%s)", query, tender_id)
        # tender_id None : appel à un seul argument, identique à l'origine (compat. des doubles de test).
        base_retriever = (
            self._vectorstore.as_retriever(self._retrieval_top_k)
            if tender_id is None
            else self._vectorstore.as_retriever(self._retrieval_top_k, tender_id=tender_id)
        )
        retriever = ContextualCompressionRetriever(
            base_compressor=self._reranker.get_compressor(),
            base_retriever=base_retriever,
        )

        # invoke() est bloquant (embedding de la requête + reranking cross-encoder CPU-bound)
        # et fusionne, dans un unique appel LangChain, l'embedding de la requête, la recherche
        # hybride Qdrant PUIS le reranking. Ce timing couvre donc les trois ; le reranking seul est
        # mesuré séparément dans le reranker (BgeCrossEncoderReranker), d'où l'on déduit
        # embedding+Qdrant par différence (cf. PERF_NOTES.md).
        with log_duration(logger, "retrieval (embedding+Qdrant+reranking)", top_k=self._retrieval_top_k):
            documents: list[Document] = await asyncio.to_thread(retriever.invoke, query)
        logger.info("Recherche terminée : %d chunk(s) après reranking", len(documents))

        return [
    RetrievedChunk(
        content=doc.page_content,
        score=doc.metadata.get("relevance_score"),
        source=doc.metadata.get("source"),
        title=doc.metadata.get("title"),
        document_id=doc.metadata.get("document_id"),
        tender_id=doc.metadata.get("tender_id"),
    )
    for doc in documents
]
