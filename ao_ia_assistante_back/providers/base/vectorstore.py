# providers/base/vectorstore.py

from abc import ABC, abstractmethod

from langchain_core.documents import Document
from langchain_core.retrievers import BaseRetriever


class BaseVectorStoreProvider(ABC):
    """Interface pour un fournisseur de base vectorielle (recherche hybride dense + sparse)."""

    @abstractmethod
    async def add_documents(self, chunks: list[Document]) -> int:
        """
        Indexe une liste de chunks dans la base vectorielle.

        Args:
            chunks: Chunks à indexer.

        Returns:
            Nombre de chunks indexés.
        """
        raise NotImplementedError

    @abstractmethod
    def as_retriever(self, k: int, tender_id: str | None = None) -> BaseRetriever:
        """
        Retourne un retriever hybride de base (avant reranking) limité à k résultats.

        Args:
            k: Nombre de candidats à récupérer.
            tender_id: Si fourni, restreint la recherche aux chunks de cet appel d'offre
                (filtre sur le payload `metadata.tender_id`). None = pas de filtre.
        """
        raise NotImplementedError

    @abstractmethod
    async def document_exists(self, document_id: str) -> bool:
        """
        Vérifie si des chunks sont déjà indexés pour ce document (metadata `document_id`).

        Args:
            document_id: Identifiant du document (= TenderFile.id), stocké en metadata
                lors de l'ingestion.

        Returns:
            True si au moins un chunk existe déjà pour ce `document_id`.
        """
        raise NotImplementedError

    @abstractmethod
    async def delete_documents(self, document_id: str) -> None:
        """
        Supprime tous les chunks indexés pour ce document (filtre sur metadata `document_id`).

        No-op si aucun chunk ne correspond (ex. document jamais indexé avec succès).

        Args:
            document_id: Identifiant du document (= TenderFile.id).
        """
        raise NotImplementedError

    @abstractmethod
    async def health_check(self) -> bool:
        """Vérifie que la base vectorielle est joignable."""
        raise NotImplementedError
