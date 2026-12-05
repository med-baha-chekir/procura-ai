# providers/stores/qdrant_vectorstore.py

import asyncio
import logging

from langchain_core.documents import Document
from langchain_core.retrievers import BaseRetriever
from langchain_qdrant import QdrantVectorStore, RetrievalMode, SparseEmbeddings
from langchain_core.embeddings import Embeddings
from qdrant_client import QdrantClient, models
from qdrant_client.http.models import Distance, SparseVectorParams, VectorParams

from providers.base.vectorstore import BaseVectorStoreProvider

logger = logging.getLogger(__name__)

# BAAI/bge-m3 produit des vecteurs denses de dimension fixe 1024 ; couplé au modèle,
# donc pas exposé en configuration séparée (changer de modèle dense implique de changer cette valeur ici).
DENSE_VECTOR_SIZE = 1024
DENSE_VECTOR_NAME = "dense"
SPARSE_VECTOR_NAME = "sparse"

# Clés de payload Qdrant. Le préfixe "metadata." vient de LangChain, qui imbrique les
# métadonnées du Document sous cette clé. Utilisées pour les index de payload, la dédup
# (document_exists), la purge (delete_documents) et le filtrage de recherche par AO.
DOCUMENT_ID_PAYLOAD_KEY = "metadata.document_id"
TENDER_ID_PAYLOAD_KEY = "metadata.tender_id"


class QdrantVectorStoreProvider(BaseVectorStoreProvider):
    """Vectorstore Qdrant en mode hybride (dense + sparse), fusion RRF déléguée à Qdrant."""

    def __init__(
        self,
        url: str,
        collection_name: str,
        dense_embeddings: Embeddings,
        sparse_embeddings: SparseEmbeddings,
    ) -> None:
        self._client = QdrantClient(url=url)
        self._collection_name = collection_name
        self._ensure_collection()

        self._vectorstore = QdrantVectorStore(
            client=self._client,
            collection_name=collection_name,
            embedding=dense_embeddings,
            sparse_embedding=sparse_embeddings,
            retrieval_mode=RetrievalMode.HYBRID,
            vector_name=DENSE_VECTOR_NAME,
            sparse_vector_name=SPARSE_VECTOR_NAME,
        )
        logger.info("QdrantVectorStore prêt (collection='%s', mode=HYBRID)", collection_name)

    def _ensure_collection(self) -> None:
        if self._client.collection_exists(self._collection_name):
            logger.info("Collection Qdrant '%s' déjà existante", self._collection_name)
            self._ensure_payload_indexes()
            return

        logger.info("Création de la collection Qdrant '%s'", self._collection_name)
        self._client.create_collection(
            collection_name=self._collection_name,
            vectors_config={
                DENSE_VECTOR_NAME: VectorParams(size=DENSE_VECTOR_SIZE, distance=Distance.COSINE)
            },
            sparse_vectors_config={
                SPARSE_VECTOR_NAME: SparseVectorParams(index=models.SparseIndexParams(on_disk=False))
            },
        )
        self._ensure_payload_indexes()

    def _ensure_payload_indexes(self) -> None:
        """Index de payload sur document_id et tender_id (filtrage dédup / purge / recherche ciblée)."""
        for field in (DOCUMENT_ID_PAYLOAD_KEY, TENDER_ID_PAYLOAD_KEY):
            try:
                self._client.create_payload_index(
                    collection_name=self._collection_name,
                    field_name=field,
                    field_schema=models.PayloadSchemaType.KEYWORD,
                )
            except Exception:
                # Idempotent : l'index existe déjà (collection préexistante) -> on ignore.
                logger.debug("Index de payload '%s' déjà présent ou non créé", field)

    async def add_documents(self, chunks: list[Document]) -> int:
        # L'ajout (calcul des embeddings dense+sparse + upsert) est bloquant : déporté en threadpool
        # pour ne pas geler la boucle d'événements FastAPI.
        added_ids = await asyncio.to_thread(self._vectorstore.add_documents, chunks)
        logger.info("%d chunk(s) indexé(s) dans '%s'", len(added_ids), self._collection_name)
        return len(added_ids)

    def as_retriever(self, k: int, tender_id: str | None = None) -> BaseRetriever:
        search_kwargs: dict = {"k": k}
        if tender_id is not None:
            # L'index de payload sur metadata.tender_id existe déjà (_ensure_payload_indexes) :
            # simple filtre Qdrant appliqué à la recherche hybride, pas de ré-indexation.
            search_kwargs["filter"] = models.Filter(
                must=[
                    models.FieldCondition(
                        key=TENDER_ID_PAYLOAD_KEY,
                        match=models.MatchValue(value=tender_id),
                    )
                ]
            )
        return self._vectorstore.as_retriever(search_kwargs=search_kwargs)

    async def document_exists(self, document_id: str) -> bool:
        def _scroll() -> bool:
            points, _ = self._client.scroll(
                collection_name=self._collection_name,
                scroll_filter=models.Filter(
                    must=[
                        models.FieldCondition(
                            key=DOCUMENT_ID_PAYLOAD_KEY,
                            match=models.MatchValue(value=document_id),
                        )
                    ]
                ),
                limit=1,
            )
            return len(points) > 0

        return await asyncio.to_thread(_scroll)

    async def delete_documents(self, document_id: str) -> None:
        def _delete() -> None:
            self._client.delete(
                collection_name=self._collection_name,
                points_selector=models.FilterSelector(
                    filter=models.Filter(
                        must=[
                            models.FieldCondition(
                                key=DOCUMENT_ID_PAYLOAD_KEY,
                                match=models.MatchValue(value=document_id),
                            )
                        ]
                    )
                ),
            )

        await asyncio.to_thread(_delete)
        logger.info("Chunks Qdrant purgés pour document_id=%s (collection '%s')", document_id, self._collection_name)

    async def health_check(self) -> bool:
        try:
            await asyncio.to_thread(self._client.get_collections)
            return True
        except Exception:
            logger.exception("Healthcheck Qdrant en échec")
            return False
