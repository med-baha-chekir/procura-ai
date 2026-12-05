# api/dependencies.py

from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import get_db
from core.security import InvalidTokenError, decode_access_token
from models.user import User
from pipeline.rag_pipeline import RagPipeline
from providers.base.llm import BaseChatLLM
from services.auth_service import AuthService
from services.conversation_store import ConversationStore

# Schéma de sécurité "Bearer" : ajoute le bouton "Authorize" dans Swagger (/api/docs).
# auto_error=False pour renvoyer nous-mêmes un 401 (et non un 403) quand l'en-tête manque.
bearer_scheme = HTTPBearer(
    auto_error=False,
    description="Jeton JWT obtenu via POST /api/auth/login",
)


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(
        status.HTTP_401_UNAUTHORIZED,
        detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


async def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> User:
    """
    Dépendance FastAPI : exige un en-tête `Authorization: Bearer <jeton>` valide et retourne
    l'utilisateur correspondant. Lève 401 si le jeton est absent, invalide, expiré, ou si
    l'utilisateur n'existe plus.
    """
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise _unauthorized("Authentification requise.")

    try:
        user_id = decode_access_token(credentials.credentials)
    except InvalidTokenError:
        raise _unauthorized("Jeton invalide ou expiré.")

    user = await AuthService(db).get_by_id(user_id)
    if user is None:
        raise _unauthorized("Utilisateur introuvable.")
    return user


def get_rag_pipeline(request: Request) -> RagPipeline:
    """Dépendance FastAPI : retourne le RagPipeline singleton initialisé au démarrage (lifespan)."""
    rag_pipeline = getattr(request.app.state, "rag_pipeline", None)
    if rag_pipeline is None:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Pipeline RAG non prêt.",
        )
    return rag_pipeline


def get_rag_pipeline_optional(request: Request) -> RagPipeline | None:
    """
    Variante tolérante : retourne None si le pipeline n'est pas initialisé, au lieu de lever.

    Utilisée par les opérations qui ne doivent JAMAIS être bloquées par l'indisponibilité
    du RAG/Qdrant (ex. suppression d'un fichier : la purge des vecteurs est best-effort).
    """
    return getattr(request.app.state, "rag_pipeline", None)


def get_ollama_client(request: Request) -> BaseChatLLM:
    """Dépendance FastAPI : client LLM (Ollama) singleton initialisé au démarrage (lifespan)."""
    ollama_client = getattr(request.app.state, "ollama_client", None)
    if ollama_client is None:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Client LLM non prêt.",
        )
    return ollama_client


def get_conversation_store(request: Request) -> ConversationStore:
    """Dépendance FastAPI : store d'état conversationnel singleton (lifespan)."""
    store = getattr(request.app.state, "conversation_store", None)
    if store is None:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Store de conversation non prêt.",
        )
    return store
