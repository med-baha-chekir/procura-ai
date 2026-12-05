# providers/parsers/docling_parser.py

import logging
from pathlib import Path

from docling.document_converter import DocumentConverter
from langchain_core.documents import Document
from langchain_docling import DoclingLoader
from langchain_docling.loader import ExportType

from providers.base.parser import BaseDocumentParser

logger = logging.getLogger(__name__)

SUPPORTED_EXTENSIONS = {".pdf", ".docx"}


class DoclingDocumentParser(BaseDocumentParser):
    """Extraction de PDF/DOCX via Docling, en préservant la structure (tableaux inclus)."""

    def __init__(self) -> None:
        # DocumentConverter charge les modèles de layout/table Docling : coûteux,
        # donc instancié une seule fois et réutilisé pour tous les fichiers.
        self._converter = DocumentConverter()

    def load(self, file_path: str) -> list[Document]:
        """
        Extrait un PDF/DOCX en Document(s) LangChain (contenu Markdown, tableaux préservés).

        Raises:
            ValueError: Fichier introuvable ou extension non supportée.
            RuntimeError: Échec de conversion Docling ou contenu vide.
        """
        path = Path(file_path)
        if not path.exists():
            raise ValueError(f"Fichier introuvable : {file_path}")
        if path.suffix.lower() not in SUPPORTED_EXTENSIONS:
            raise ValueError(
                f"Format de fichier non supporté : '{path.suffix}'. "
                f"Formats acceptés : {', '.join(sorted(SUPPORTED_EXTENSIONS))}."
            )

        logger.info("Extraction Docling démarrée pour %s", path.name)
        try:
            loader = DoclingLoader(
                file_path=str(path),
                converter=self._converter,
                export_type=ExportType.MARKDOWN,
            )
            documents = loader.load()
        except Exception as exc:
            raise RuntimeError(f"Échec de l'extraction du fichier '{path.name}' : {exc}") from exc

        if not documents or not any(doc.page_content.strip() for doc in documents):
            raise RuntimeError(f"Le fichier '{path.name}' est vide ou n'a produit aucun contenu extractible.")

        logger.info("Extraction Docling terminée pour %s : %d document(s)", path.name, len(documents))
        return documents
