# providers/base/llm.py

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator


class BaseChatLLM(ABC):
    """
    Interface pour un client de génération de texte (LLM de chat).

    Décrit la surface consommée par les services (synthèse, conversation) et les routes,
    sans coupler ceux-ci à Ollama : une autre implémentation (OpenAI, vLLM, ...) peut la
    satisfaire. Les échecs de disponibilité sont signalés par une exception dédiée du
    fournisseur concret (cf. OllamaUnavailableError).
    """

    @abstractmethod
    async def ensure_available(self) -> None:
        """
        Vérifie que le service LLM est joignable ET que le modèle configuré est chargé.

        Raises:
            Exception fournisseur (ex. OllamaUnavailableError) si le service est injoignable
            ou si le modèle n'est pas disponible. Sert de garde AVANT d'ouvrir un flux HTTP
            de streaming (une fois le 200 envoyé, on ne peut plus renvoyer un 503).
        """
        raise NotImplementedError

    @abstractmethod
    async def generate_json(self, prompt: str) -> dict:
        """
        Génère une réponse contrainte au format JSON et la parse en dict.

        Args:
            prompt: Invite complète (consignes + contexte).

        Returns:
            Le JSON renvoyé par le modèle, parsé. Dict vide si la réponse n'est pas parsable.
        """
        raise NotImplementedError

    @abstractmethod
    def stream_generate(self, prompt: str) -> AsyncIterator[str]:
        """
        Génère une réponse en streaming, token par token.

        Args:
            prompt: Invite complète (consignes + contexte).

        Returns:
            Un itérateur asynchrone de fragments de texte (à concaténer côté appelant).
        """
        raise NotImplementedError
