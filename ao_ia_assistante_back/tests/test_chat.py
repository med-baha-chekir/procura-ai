# tests/test_chat.py
#
# Tests de la route POST /api/chat appelée directement (sans serveur), avec des doubles.
# On couvre : le 503 quand Ollama est indisponible (garde avant ouverture du flux), et le
# contenu du flux SSE (événements sérialisés en `data: {json}`).

import json
from collections.abc import AsyncIterator

import pytest
from fastapi import HTTPException

from api.routes.chat import chat
from models.schemas import ChatRequest, RetrievedChunk
from providers.base.llm import BaseChatLLM
from providers.llm.ollama_client import OllamaUnavailableError
from services.conversation_store import InMemoryConversationStore

pytestmark = pytest.mark.asyncio


class FakeLLM(BaseChatLLM):
    def __init__(self, decision: dict, tokens: list[str] | None = None, available: bool = True) -> None:
        self._decision = decision
        self._tokens = tokens or []
        self.available = available

    async def ensure_available(self) -> None:
        if not self.available:
            raise OllamaUnavailableError("Le modèle 'mistral' n'est pas disponible.")

    async def generate_json(self, prompt: str) -> dict:
        return self._decision

    async def stream_generate(self, prompt: str) -> AsyncIterator[str]:
        for token in self._tokens:
            yield token


class FakeRag:
    def __init__(self, chunks: list[RetrievedChunk]) -> None:
        self._chunks = chunks

    async def search(self, query: str, tender_id: str | None = None) -> list[RetrievedChunk]:
        return self._chunks


class _FakeResult:
    def __init__(self, rows: list | None = None) -> None:
        self._rows = rows or []

    def all(self) -> list:
        return self._rows


class FakeSession:
    """Session Postgres factice : `list_identities` remonte les (id, title) fournis (ou rien)."""

    def __init__(self, tender_rows: list[tuple[str, str]] | None = None) -> None:
        self._tender_rows = tender_rows or []

    async def execute(self, *args, **kwargs) -> _FakeResult:
        return _FakeResult(self._tender_rows)


def _parse_sse(body: str) -> list[dict]:
    events = []
    for block in body.strip().split("\n\n"):
        assert block.startswith("data: ")
        events.append(json.loads(block[len("data: "):]))
    return events


async def test_chat_returns_503_when_model_unavailable():
    llm = FakeLLM(decision={}, available=False)
    with pytest.raises(HTTPException) as exc_info:
        await chat(ChatRequest(message="bonjour"), FakeRag([]), llm, InMemoryConversationStore(), FakeSession())
    assert exc_info.value.status_code == 503


async def test_chat_streams_clarification_as_sse():
    llm = FakeLLM(decision={"action": "clarify", "question": "Quel appel d'offre ?"})
    # Catalogue de deux AO : ils doivent revenir comme candidats structurés dans l'événement.
    session = FakeSession(tender_rows=[("t-1", "Projet vidéosurveillance"), ("t-2", "Fournitures bureau")])
    response = await chat(ChatRequest(message="aide"), FakeRag([]), llm, InMemoryConversationStore(), session)

    assert response.media_type == "text/event-stream"
    body = "".join([chunk async for chunk in response.body_iterator])
    events = _parse_sse(body)

    assert events[0]["type"] == "conversation"
    assert events[0]["conversation_id"]
    assert events[1] == {
        "type": "clarification",
        "content": "Quel appel d'offre ?",
        "candidates": [
            {"id": "t-1", "title": "Projet vidéosurveillance"},
            {"id": "t-2", "title": "Fournitures bureau"},
        ],
    }


async def test_chat_streams_answer_and_sources_as_sse():
    chunks = [RetrievedChunk(content="Extrait pertinent", source="cctp.pdf")]
    llm = FakeLLM(decision={"action": "search", "refined_query": "q"}, tokens=["Ré", "ponse"])
    response = await chat(ChatRequest(message="q"), FakeRag(chunks), llm, InMemoryConversationStore(), FakeSession())

    body = "".join([chunk async for chunk in response.body_iterator])
    events = _parse_sse(body)
    types = [event["type"] for event in events]

    assert types[0] == "conversation"
    assert types[-1] == "sources"
    assert "answer" in types
    answer = "".join(event["content"] for event in events if event["type"] == "answer")
    assert answer == "Réponse"
    assert events[-1]["sources"][0]["content"] == "Extrait pertinent"
