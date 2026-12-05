# tests/test_synthesis_service.py
#
# Tests unitaires du service de synthèse/réponse, avec un LLM factice. On vérifie que le
# contexte (chunks) est bien transmis au modèle et que la sortie est correctement formée.

from collections.abc import AsyncIterator

import pytest

from providers.base.llm import BaseChatLLM
from services.synthesis_service import stream_answer

pytestmark = pytest.mark.asyncio


class RecordingLLM(BaseChatLLM):
    def __init__(self, json_response: dict | None = None, tokens: list[str] | None = None) -> None:
        self._json_response = json_response or {}
        self._tokens = tokens or []
        self.last_prompt: str | None = None

    async def ensure_available(self) -> None:  # pragma: no cover - non utilisé ici
        return None

    async def generate_json(self, prompt: str) -> dict:
        self.last_prompt = prompt
        return self._json_response

    async def stream_generate(self, prompt: str) -> AsyncIterator[str]:
        self.last_prompt = prompt
        for token in self._tokens:
            yield token


async def test_stream_answer_yields_tokens_and_includes_context_in_prompt():
    llm = RecordingLLM(tokens=["Voici ", "la ", "réponse."])

    tokens = [token async for token in stream_answer(llm, "Quelle mission ?", ["chunk A", "chunk B"])]

    assert "".join(tokens) == "Voici la réponse."
    assert "chunk A" in llm.last_prompt
    assert "chunk B" in llm.last_prompt
    assert "Quelle mission ?" in llm.last_prompt
