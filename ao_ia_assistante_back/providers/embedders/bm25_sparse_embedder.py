# providers/embedders/bm25_sparse_embedder.py

import logging

from langchain_qdrant import FastEmbedSparse, SparseEmbeddings

from providers.base.embedder import BaseSparseEmbedder

logger = logging.getLogger(__name__)


class Bm25SparseEmbedder(BaseSparseEmbedder):
    """Embeddings sparse via BM25 (Qdrant/BM25, FastEmbed)."""

    def __init__(self, model_name: str) -> None:
        logger.info("Chargement du modèle d'embeddings sparse '%s'", model_name)
        self._embeddings = FastEmbedSparse(model_name=model_name)
        logger.info("Modèle d'embeddings sparse '%s' chargé", model_name)

    def get_embeddings(self) -> SparseEmbeddings:
        return self._embeddings
