# tests/test_bm25_sparse_embedder.py
#
# Test unitaire de Bm25SparseEmbedder. Le __init__ charge un vrai modèle FastEmbed (BM25) :
# on MOCKE FastEmbedSparse (aucun téléchargement/chargement de poids) et on vérifie que le
# modèle construit est bien celui exposé par get_embeddings, avec le bon nom passé.

from providers.embedders import bm25_sparse_embedder
from providers.embedders.bm25_sparse_embedder import Bm25SparseEmbedder


def test_get_embeddings_returns_constructed_model(monkeypatch):
    captured = {}

    class _FakeFastEmbedSparse:
        def __init__(self, model_name):
            captured["model_name"] = model_name

    monkeypatch.setattr(bm25_sparse_embedder, "FastEmbedSparse", _FakeFastEmbedSparse)

    embedder = Bm25SparseEmbedder("Qdrant/BM25")

    assert captured["model_name"] == "Qdrant/BM25"
    assert isinstance(embedder.get_embeddings(), _FakeFastEmbedSparse)
