# api/routes/query.py

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from api.dependencies import get_rag_pipeline
from models.schemas import QueryRequest, QueryResponse
from pipeline.rag_pipeline import RagPipeline

logger = logging.getLogger(__name__)

router = APIRouter(tags=["RAG - Query"])
RagDep = Annotated[RagPipeline, Depends(get_rag_pipeline)]


@router.post("/query")
async def query_documents(payload: QueryRequest, rag_pipeline: RagDep) -> QueryResponse:
    """Recherche hybride (dense + sparse) avec reranking, sans génération LLM."""
    try:
        results = await rag_pipeline.search(payload.query)
    except Exception as exc:
        logger.exception("Échec de la recherche pour la requête '%s'", payload.query)
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, "Échec de la recherche.") from exc

    return QueryResponse(results=results)
