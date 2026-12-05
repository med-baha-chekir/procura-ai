# tests/test_bge_m3_embedder.py
#
# Test unitaire de BgeM3DenseEmbedder. Le __init__ charge un vrai modèle HuggingFace
# (BAAI/bge-m3) : on MOCKE HuggingFaceEmbeddings (aucun chargement de poids) et on vérifie
# les kwargs de configuration + que get_embeddings expose le modèle construit.

from providers.embedders import bge_m3_embedder
from providers.embedders.bge_m3_embedder import BgeM3DenseEmbedder


def test_get_embeddings_returns_model_configured_with_device(monkeypatch):
    captured = {}

    class _FakeHuggingFaceEmbeddings:
        def __init__(self, model_name, model_kwargs, encode_kwargs):
            captured.update(
                model_name=model_name,
                model_kwargs=model_kwargs,
                encode_kwargs=encode_kwargs,
            )

    monkeypatch.setattr(bge_m3_embedder, "HuggingFaceEmbeddings", _FakeHuggingFaceEmbeddings)

    embedder = BgeM3DenseEmbedder("BAAI/bge-m3", device="cuda")

    assert captured["model_name"] == "BAAI/bge-m3"
    assert captured["model_kwargs"] == {"device": "cuda"}
    assert captured["encode_kwargs"] == {"normalize_embeddings": True}
    assert isinstance(embedder.get_embeddings(), _FakeHuggingFaceEmbeddings)


def test_device_defaults_to_cpu(monkeypatch):
    captured = {}

    class _FakeHuggingFaceEmbeddings:
        def __init__(self, model_name, model_kwargs, encode_kwargs):
            captured.update(model_kwargs=model_kwargs)

    monkeypatch.setattr(bge_m3_embedder, "HuggingFaceEmbeddings", _FakeHuggingFaceEmbeddings)

    BgeM3DenseEmbedder("BAAI/bge-m3")

    assert captured["model_kwargs"] == {"device": "cpu"}
