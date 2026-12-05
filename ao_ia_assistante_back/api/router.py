# api/router.py

from fastapi import APIRouter, Depends

from core.config import get_settings
from api.dependencies import get_current_user
from api.routes import auth, chat, ingestion, query, tenders

settings = get_settings()

# Toutes les routes métier exigent un jeton JWT valide (Authorization: Bearer <jeton>).
# Seules /api/auth/register et /api/auth/login (et /health, hors de ce routeur) sont publiques.
protected = [Depends(get_current_user)]

api_router = APIRouter(prefix="/api")
api_router.include_router(auth.router)
api_router.include_router(tenders.router, dependencies=protected)
api_router.include_router(query.router, dependencies=protected)
api_router.include_router(chat.router, dependencies=protected)

# POST /ingest : indexation RAG d'un fichier isolé (sans rattachement à un appel d'offre).
# Outil de debug uniquement — non exposé en production. Le flux nominal est
# POST /api/tenders/{tender_id}/files (orchestration Postgres + MinIO + Qdrant).
if settings.ENVIRONMENT == "development":
    api_router.include_router(ingestion.router, dependencies=protected)
