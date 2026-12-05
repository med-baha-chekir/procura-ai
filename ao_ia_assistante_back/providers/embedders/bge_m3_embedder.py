# providers/embedders/bge_m3_embedder.py

import logging

from langchain_core.embeddings import Embeddings
from langchain_huggingface import HuggingFaceEmbeddings

from providers.base.embedder import BaseDenseEmbedder

logger = logging.getLogger(__name__)


class BgeM3DenseEmbedder(BaseDenseEmbedder):
    """Embeddings denses via BAAI/bge-m3 (HuggingFace, local)."""

    def __init__(self, model_name: str, device: str = "cpu") -> None:
        logger.info("Chargement du modèle d'embeddings dense '%s' (device=%s)", model_name, device)
        self._embeddings = HuggingFaceEmbeddings(
            model_name=model_name,
            model_kwargs={"device": device},
            encode_kwargs={"normalize_embeddings": True},
        )
        logger.info("Modèle d'embeddings dense '%s' chargé", model_name)

    def get_embeddings(self) -> Embeddings:
        return self._embeddings
