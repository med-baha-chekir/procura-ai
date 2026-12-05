# api/routes/chat.py

import json
import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from api.dependencies import get_conversation_store, get_ollama_client, get_rag_pipeline
from core.config import get_settings
from core.database import get_db
from models.schemas import ChatRequest
from pipeline.rag_pipeline import RagPipeline
from providers.base.llm import BaseChatLLM
from providers.llm.ollama_client import OllamaUnavailableError
from services.conversation_store import ConversationStore
from services.conversational_query_service import ConversationalQueryService
from services.tender_service import TenderService

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Chat"])

RagDep = Annotated[RagPipeline, Depends(get_rag_pipeline)]
LlmDep = Annotated[BaseChatLLM, Depends(get_ollama_client)]
StoreDep = Annotated[ConversationStore, Depends(get_conversation_store)]
DbDep = Annotated[AsyncSession, Depends(get_db)]


@router.post("/chat")
async def chat(
    payload: ChatRequest,
    rag_pipeline: RagDep,
    llm: LlmDep,
    store: StoreDep,
    db: DbDep,
) -> StreamingResponse:
    """
    Chat conversationnel : pose des questions de clarification puis répond via RAG + LLM.

    Réponse en Server-Sent Events (text/event-stream). Chaque événement est une ligne
    `data: {json}` où le JSON porte une clé `type` :
      - "conversation" : {conversation_id} (toujours en premier ; id neuf si non fourni) ;
      - "clarification" : {content, candidates: [{id, title}...]} (question de clarification +
        AO candidats structurés pour des boutons cliquables côté frontend ; fin du tour) ;
      - "answer" : {content} (fragment de réponse, émis en continu) ;
      - "sources" : {sources: [RetrievedChunk...]} (extraits utilisés, après la réponse) ;
      - "error" : {content} (échec de génération survenu après l'ouverture du flux).
    """
    # Garde AVANT d'ouvrir le flux : une fois le 200 envoyé, on ne peut plus renvoyer un 503.
    try:
        await llm.ensure_available()
    except OllamaUnavailableError as exc:
        logger.warning("Chat indisponible : %s", exc)
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc

    # TenderService(db) satisfait le Protocol SupportsTenderCatalog (list_identities).
    # La session Postgres reste ouverte pendant le streaming (teardown après envoi complet).
    # Le seuil de pertinence vient de la configuration (RAG_RELEVANCE_THRESHOLD, réglable via env).
    service = ConversationalQueryService(
        rag_pipeline,
        llm,
        store,
        TenderService(db),
        relevance_threshold=get_settings().RAG_RELEVANCE_THRESHOLD,
    )

    async def event_stream():
        async for event in service.handle_message(
            payload.conversation_id, payload.message, payload.tender_id
        ):
            yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
