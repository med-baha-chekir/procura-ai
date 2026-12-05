# tests/test_bge_cross_encoder_reranker.py

from langchain_core.documents import Document

from providers.rerankers import bge_cross_encoder_reranker
from providers.rerankers.bge_cross_encoder_reranker import (
    BgeCrossEncoderReranker,
    _TruncatedCrossEncoderReranker,
)


class FakeCrossEncoder:
    """Modèle factice : évite de charger un vrai cross-encoder dans les tests unitaires."""

    def __init__(self, scores: list[float]) -> None:
        self._scores = scores
        self.seen_pairs: list[tuple[str, str]] = []

    def score(self, pairs: list[tuple[str, str]]) -> list[float]:
        self.seen_pairs = pairs
        return self._scores


def test_score_computed_on_truncated_text_but_full_content_returned():
    huge_content = "A" * 10_000
    model = FakeCrossEncoder(scores=[0.7])
    compressor = _TruncatedCrossEncoderReranker(model=model, top_n=3, max_chars=3000)

    documents = [Document(page_content=huge_content, metadata={"source": "cctp.pdf"})]
    results = compressor.compress_documents(documents, "quels sont les critères ?")

    assert len(model.seen_pairs[0][1]) == 3000
    assert len(results[0].page_content) == 10_000
    # Le score du modèle (déjà une probabilité [0, 1]) est stocké tel quel, sans re-normalisation.
    assert results[0].metadata["relevance_score"] == 0.7


def test_documents_sorted_by_score_descending_and_limited_to_top_n():
    model = FakeCrossEncoder(scores=[0.1, 0.9, 0.5])
    compressor = _TruncatedCrossEncoderReranker(model=model, top_n=2)

    documents = [
        Document(page_content="doc bas score", metadata={}),
        Document(page_content="doc haut score", metadata={}),
        Document(page_content="doc score moyen", metadata={}),
    ]
    results = compressor.compress_documents(documents, "query")

    assert len(results) == 2
    assert results[0].page_content == "doc haut score"
    assert results[0].metadata["relevance_score"] == 0.9
    assert results[1].page_content == "doc score moyen"
    assert results[1].metadata["relevance_score"] == 0.5


def test_model_score_is_stored_verbatim_without_extra_normalization():
    # Garde-fou anti double-sigmoïde. sentence-transformers CrossEncoder.predict() applique déjà
    # une Sigmoid (num_labels == 1 pour bge-reranker-v2-m3) : model.score() renvoie DÉJÀ des
    # probabilités [0, 1]. Ces valeurs sont exactement celles observées en test manuel réel.
    # Le reranker doit les conserver telles quelles ; ré-appliquer une sigmoïde les écraserait
    # vers 0.5 (sigmoid(0.9625)=0.72, sigmoid(0.0052)=0.50), ce que ce test interdit.
    observed_probabilities = [0.9625, 0.0505, 0.0052]
    model = FakeCrossEncoder(scores=list(observed_probabilities))
    compressor = _TruncatedCrossEncoderReranker(model=model, top_n=3)

    documents = [Document(page_content=f"doc {i}", metadata={}) for i in range(3)]
    results = compressor.compress_documents(documents, "requête ambiguë")

    returned = [doc.metadata["relevance_score"] for doc in results]
    # Valeurs conservées à l'identique (triées décroissant), pas regroupées autour de 0.5.
    assert returned == [0.9625, 0.0505, 0.0052]
    assert all(0.0 <= s <= 1.0 for s in returned)


def test_empty_documents_returns_empty_list():
    compressor = _TruncatedCrossEncoderReranker(model=FakeCrossEncoder(scores=[]), top_n=3)
    assert compressor.compress_documents([], "query") == []


# ── BgeCrossEncoderReranker : chargement du modèle (mocké) + wiring du compressor ──

def test_reranker_wraps_cross_encoder_in_truncated_compressor(monkeypatch):
    """Le __init__ charge un vrai cross-encoder : on MOCKE HuggingFaceCrossEncoder et on
    vérifie que get_compressor() expose un _TruncatedCrossEncoderReranker câblé sur ce
    modèle, avec le top_n demandé — sans charger le moindre poids."""
    captured = {}

    class _FakeHuggingFaceCrossEncoder:
        def __init__(self, model_name, model_kwargs):
            captured.update(model_name=model_name, model_kwargs=model_kwargs)

    monkeypatch.setattr(
        bge_cross_encoder_reranker, "HuggingFaceCrossEncoder", _FakeHuggingFaceCrossEncoder
    )

    reranker = BgeCrossEncoderReranker("BAAI/bge-reranker-v2-m3", top_n=7, device="cuda")

    assert captured["model_name"] == "BAAI/bge-reranker-v2-m3"
    assert captured["model_kwargs"] == {"device": "cuda"}

    compressor = reranker.get_compressor()
    assert isinstance(compressor, _TruncatedCrossEncoderReranker)
    assert compressor.top_n == 7
    assert isinstance(compressor.model, _FakeHuggingFaceCrossEncoder)
