# providers/base/parser.py

from abc import ABC, abstractmethod

from langchain_core.documents import Document


class BaseDocumentParser(ABC):
    """Interface pour l'extraction de documents (PDF/DOCX) en Document LangChain."""

    @abstractmethod
    def load(self, file_path: str) -> list[Document]:
        """
        Extrait le contenu d'un fichier en une liste de Document LangChain.

        Args:
            file_path: Chemin absolu du fichier à extraire.

        Returns:
            Liste de Document (un ou plusieurs, selon le découpage natif du parser).

        Raises:
            ValueError: Format de fichier non supporté.
            RuntimeError: Échec d'extraction (fichier corrompu ou vide).
        """
        raise NotImplementedError
