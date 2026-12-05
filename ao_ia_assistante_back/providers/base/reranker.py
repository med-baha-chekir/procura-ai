# providers/base/reranker.py

from abc import ABC, abstractmethod

from langchain_core.documents.compressor import BaseDocumentCompressor


class BaseReranker(ABC):
    """Interface pour un fournisseur de reranking (cross-encoder ou autre)."""

    @abstractmethod
    def get_compressor(self) -> BaseDocumentCompressor:
        """Retourne le compressor LangChain utilisable dans un ContextualCompressionRetriever."""
        raise NotImplementedError
