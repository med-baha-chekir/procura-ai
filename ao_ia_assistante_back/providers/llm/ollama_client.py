# providers/llm/ollama_client.py

import json
import logging
from collections.abc import AsyncIterator

import httpx

from providers.base.llm import BaseChatLLM

logger = logging.getLogger(__name__)

# Timeout généreux : la génération CPU d'un modèle 7B (mistral) peut être lente.
DEFAULT_TIMEOUT_SECONDS = 120

# Défauts d'échantillonnage. Alignés sur core.config (DECISION_LLM_TEMPERATURE, etc.) ; ces
# valeurs servent de repli aux appels directs/tests. La décision produit un JSON structuré
# (extraction, PAS génération créative) : température 0 = greedy = reproductible. La réponse
# rédigée tolère un peu d'aléa (0.2) pour ne pas être robotiquement identique, tout en restant
# factuelle et groundée sur les extraits.
DEFAULT_DECISION_TEMPERATURE = 0.0
DEFAULT_ANSWER_TEMPERATURE = 0.2
# Graine fixée pour l'appel de décision : renforce le déterminisme au-delà de la seule
# température 0 (si le serveur applique un échantillonnage résiduel). Supporté par l'API native
# Ollama via options.seed. None => on ne l'envoie pas (comportement serveur par défaut).
DEFAULT_DECISION_SEED: int | None = 0


class OllamaUnavailableError(RuntimeError):
    """
    Ollama est injoignable ou le modèle configuré n'est pas chargé.

    Portée par ensure_available() et par les appels de génération. La route /api/chat la
    traduit en HTTP 503 (message clair pour l'utilisateur, ex. `ollama pull mistral`).
    """


class OllamaClient(BaseChatLLM):
    """
    Client de génération vers l'API native d'Ollama (httpx, pas de SDK).

    - decision / synthèse : POST /api/generate avec `format=json`, réponse complète.
    - réponse rédigée : POST /api/generate en streaming (NDJSON), token par token.
    """

    def __init__(
        self,
        base_url: str,
        model: str,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        decision_temperature: float = DEFAULT_DECISION_TEMPERATURE,
        answer_temperature: float = DEFAULT_ANSWER_TEMPERATURE,
        decision_seed: int | None = DEFAULT_DECISION_SEED,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._model = model
        # Paramètres d'échantillonnage passés EXPLICITEMENT à Ollama (options.*), pour ne pas
        # dépendre du défaut serveur (temp=0.8), source d'incohérence de la décision d'un appel à
        # l'autre : refined_query variait -> embedding variait -> classement Qdrant/reranker variait.
        self._decision_temperature = decision_temperature
        self._answer_temperature = answer_temperature
        self._decision_seed = decision_seed
        # Client réutilisé sur toute la durée de vie de l'app (créé au lifespan, fermé au shutdown).
        self._client = httpx.AsyncClient(timeout=timeout)

    @property
    def model(self) -> str:
        return self._model

    async def ensure_available(self) -> None:
        try:
            response = await self._client.get(f"{self._base_url}/api/tags")
            response.raise_for_status()
        except httpx.HTTPError as exc:
            logger.warning("Ollama injoignable à %s : %s", self._base_url, exc)
            raise OllamaUnavailableError(
                "Le service de génération (Ollama) est injoignable."
            ) from exc

        available = [model.get("name", "") for model in response.json().get("models", [])]
        # Ollama nomme les modèles `mistral:latest` ; on accepte le nom nu ou tout tag.
        if not any(name == self._model or name.startswith(f"{self._model}:") for name in available):
            raise OllamaUnavailableError(
                f"Le modèle '{self._model}' n'est pas disponible dans Ollama. "
                f"Exécutez `ollama pull {self._model}` puis réessayez."
            )

    def _decision_options(self) -> dict:
        # options.temperature (et options.seed si fixée) imposés pour une décision reproductible.
        options: dict = {"temperature": self._decision_temperature}
        if self._decision_seed is not None:
            options["seed"] = self._decision_seed
        return options

    async def generate_json(self, prompt: str) -> dict:
        try:
            response = await self._client.post(
                f"{self._base_url}/api/generate",
                json={
                    "model": self._model,
                    "prompt": prompt,
                    "stream": False,
                    "format": "json",
                    "options": self._decision_options(),
                },
            )
            response.raise_for_status()
        except httpx.HTTPError as exc:
            logger.exception("Échec de l'appel Ollama (generate_json)")
            raise OllamaUnavailableError("Le service de génération (Ollama) est indisponible.") from exc

        raw = response.json().get("response", "")
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            # Le modèle est censé renvoyer du JSON (format=json) ; s'il dérape, on ne casse pas
            # le flux : l'appelant décidera d'un comportement de repli.
            logger.warning("Réponse Ollama non-JSON (generate_json) : %r", raw[:200])
            return {}
        # Ollama peut renvoyer un scalaire/liste si le prompt est ambigu ; on borne au dict.
        return parsed if isinstance(parsed, dict) else {}

    async def stream_generate(self, prompt: str) -> AsyncIterator[str]:
        try:
            async with self._client.stream(
                "POST",
                f"{self._base_url}/api/generate",
                json={
                    "model": self._model,
                    "prompt": prompt,
                    "stream": True,
                    # Température basse (défaut 0.2) : réponse factuelle et stable sans être
                    # rigoureusement identique à chaque appel. Pas de seed ici : une légère
                    # variabilité de formulation est acceptable pour la rédaction.
                    "options": {"temperature": self._answer_temperature},
                },
            ) as response:
                response.raise_for_status()
                async for line in response.aiter_lines():
                    if not line.strip():
                        continue
                    chunk = json.loads(line)
                    token = chunk.get("response", "")
                    if token:
                        yield token
                    if chunk.get("done"):
                        break
        except httpx.HTTPError as exc:
            logger.exception("Échec de l'appel Ollama (stream_generate)")
            raise OllamaUnavailableError("Le service de génération (Ollama) est indisponible.") from exc

    async def aclose(self) -> None:
        await self._client.aclose()
