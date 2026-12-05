# providers/base/embedder.py

from abc import ABC, abstractmethod

from langchain_core.embeddings import Embeddings
from langchain_qdrant import SparseEmbeddings


class BaseDenseEmbedder(ABC):
    """Interface pour un fournisseur d'embeddings denses."""

    @abstractmethod
    def get_embeddings(self) -> Embeddings:
        """Retourne l'instance d'embeddings denses (chargée une seule fois)."""
        raise NotImplementedError


class BaseSparseEmbedder(ABC):
    """Interface pour un fournisseur d'embeddings sparse (ex: BM25)."""

    @abstractmethod
    def get_embeddings(self) -> SparseEmbeddings:
        """Retourne l'instance d'embeddings sparse (chargée une seule fois)."""
        raise NotImplementedError
