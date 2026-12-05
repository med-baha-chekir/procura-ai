# providers/rerankers/bge_cross_encoder_reranker.py

import logging
from collections.abc import Sequence
from typing import Any

from langchain_community.cross_encoders import HuggingFaceCrossEncoder
from langchain_core.callbacks import Callbacks
from langchain_core.documents import Document
from langchain_core.documents.compressor import BaseDocumentCompressor
from pydantic import ConfigDict

from core.timing import log_duration
from providers.base.reranker import BaseReranker

logger = logging.getLogger(__name__)

# Un cross-encoder n'a besoin que du début du texte pour juger la pertinence thématique :
# tronquer la copie envoyée au modèle pour le calcul du score évite qu'un chunk-tableau de
# plusieurs dizaines de milliers de caractères ne ralentisse le reranking. Le contenu complet
# (non tronqué) est toujours celui renvoyé dans la réponse finale.
RERANKER_MAX_CHARS = 3000


class _TruncatedCrossEncoderReranker(BaseDocumentCompressor):
    """
    Compressor de reranking cross-encoder.

    Le score est calculé sur une copie tronquée du texte (RERANKER_MAX_CHARS), mais les
    documents renvoyés conservent leur page_content complet. Le score de pertinence est
    stocké dans `metadata["relevance_score"]` (langchain_classic.CrossEncoderReranker ne le
    fait pas dans la version installée : le score y est calculé puis jeté après le tri).
    """

    model: Any
    top_n: int = 3
    max_chars: int = RERANKER_MAX_CHARS

    model_config = ConfigDict(arbitrary_types_allowed=True, extra="forbid")

    def compress_documents(
        self,
        documents: Sequence[Document],
        query: str,
        callbacks: Callbacks | None = None,
    ) -> Sequence[Document]:
        if not documents:
            return []

        pairs = [(query, doc.page_content[: self.max_chars]) for doc in documents]
        # Reranking cross-encoder isolé : c'est l'étape CPU-bound du retrieval. Mesuré à part du
        # timing global (embedding+Qdrant+reranking) posé dans RagPipeline.search — la différence
        # donne le coût embedding+Qdrant (cf. PERF_NOTES.md).
        with log_duration(logger, "reranking (cross-encoder score)", pairs=len(pairs)):
            scores = self.model.score(pairs)

        # Diagnostic : sur ce modèle, ces valeurs sont DÉJÀ des probabilités [0, 1] (voir ci-dessous).
        # À activer (LOG_LEVEL=DEBUG) pour re-vérifier empiriquement l'échelle des scores bruts.
        logger.debug("Scores bruts du cross-encoder (déjà normalisés [0,1]) : %s", scores)

        for doc, score in zip(documents, scores, strict=True):
            # NE PAS ré-appliquer de sigmoïde ici. sentence-transformers CrossEncoder.predict()
            # (appelé par HuggingFaceCrossEncoder.score()) applique déjà nn.Sigmoid() par défaut
            # quand num_labels == 1 — ce qui est le cas de BAAI/bge-reranker-v2-m3
            # (XLMRobertaForSequenceClassification, id2label={"0": "LABEL_0"}). Le score renvoyé est
            # donc déjà une probabilité dans [0, 1]. Une sigmoïde supplémentaire écrasait les scores
            # vers 0.5 (sigmoid(0)=0.5) et détruisait le signal. On conserve le score tel quel.
            doc.metadata["relevance_score"] = float(score)

        ranked = sorted(documents, key=lambda doc: doc.metadata["relevance_score"], reverse=True)
        return ranked[: self.top_n]


class BgeCrossEncoderReranker(BaseReranker):
    """Reranking via cross-encoder BAAI/bge-reranker-v2-m3."""

    def __init__(self, model_name: str, top_n: int, device: str = "cpu") -> None:
        logger.info("Chargement du reranker cross-encoder '%s' (device=%s)", model_name, device)
        cross_encoder = HuggingFaceCrossEncoder(
            model_name=model_name,
            model_kwargs={"device": device},
        )
        self._compressor = _TruncatedCrossEncoderReranker(model=cross_encoder, top_n=top_n)
        logger.info("Reranker cross-encoder '%s' chargé (top_n=%d)", model_name, top_n)

    def get_compressor(self) -> BaseDocumentCompressor:
        return self._compressor
