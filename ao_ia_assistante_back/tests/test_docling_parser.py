# tests/test_docling_parser.py
#
# Tests unitaires de DoclingDocumentParser.load(). Le __init__ charge les modèles Docling
# (layout/table) : on l'ESQUIVE via __new__ et on injecte un _converter factice. L'appel
# Docling lui-même (DoclingLoader.load) est mocké — jamais de vrai chargement de poids.
#
# On cible les CAS D'ERREUR (les 4 branches de garde) plutôt que le seul chemin heureux :
#   - fichier introuvable -> ValueError ;
#   - extension non supportée -> ValueError ;
#   - échec de conversion Docling -> RuntimeError ;
#   - contenu vide/blanc -> RuntimeError.

import pytest

from langchain_core.documents import Document

from providers.parsers import docling_parser
from providers.parsers.docling_parser import DoclingDocumentParser


def _parser() -> DoclingDocumentParser:
    """Instancie le parser SANS charger Docling (pas de __init__)."""
    parser = DoclingDocumentParser.__new__(DoclingDocumentParser)
    # Placeholder non utilisé (DoclingLoader est mocké), pas un vrai DocumentConverter :
    # incompatibilité de type assumée pour ce double de test.
    parser._converter = object()  # type: ignore[assignment]
    return parser


class _FakeLoader:
    """Remplace DoclingLoader : renvoie des documents fixés ou lève à la conversion."""

    _documents: list[Document] = []
    _raise: bool = False

    def __init__(self, *args, **kwargs):
        pass

    def load(self):
        if type(self)._raise:
            raise ValueError("PDF corrompu")
        return type(self)._documents


def _install_loader(monkeypatch, *, documents=None, raise_on_load=False):
    loader_cls = type(
        "_ConfiguredLoader",
        (_FakeLoader,),
        {"_documents": documents or [], "_raise": raise_on_load},
    )
    monkeypatch.setattr(docling_parser, "DoclingLoader", loader_cls)


# ── Cas d'erreur ─────────────────────────────────────────────────────────────

def test_load_missing_file_raises_value_error(tmp_path):
    parser = _parser()
    with pytest.raises(ValueError, match="introuvable"):
        parser.load(str(tmp_path / "absent.pdf"))


def test_load_unsupported_extension_raises_value_error(tmp_path):
    bad = tmp_path / "note.txt"
    bad.write_text("contenu")
    parser = _parser()
    with pytest.raises(ValueError, match="non supporté"):
        parser.load(str(bad))


def test_load_conversion_failure_raises_runtime_error(tmp_path, monkeypatch):
    doc = tmp_path / "doc.pdf"
    doc.write_bytes(b"%PDF-1.4")
    _install_loader(monkeypatch, raise_on_load=True)
    parser = _parser()

    with pytest.raises(RuntimeError, match="Échec de l'extraction"):
        parser.load(str(doc))


def test_load_empty_content_raises_runtime_error(tmp_path, monkeypatch):
    doc = tmp_path / "doc.pdf"
    doc.write_bytes(b"%PDF-1.4")
    # Docling renvoie un document mais son contenu est vide/blanc -> rejet.
    _install_loader(monkeypatch, documents=[Document(page_content="   \n  ", metadata={})])
    parser = _parser()

    with pytest.raises(RuntimeError, match="vide"):
        parser.load(str(doc))


# ── Chemin nominal (nécessaire pour valider que la garde ne rejette pas à tort) ──

def test_load_returns_documents_on_success(tmp_path, monkeypatch):
    doc = tmp_path / "doc.pdf"
    doc.write_bytes(b"%PDF-1.4")
    expected = [Document(page_content="# Titre\n\nContenu.", metadata={})]
    _install_loader(monkeypatch, documents=expected)
    parser = _parser()

    result = parser.load(str(doc))

    assert result == expected
