# tests/test_query.py
#
# Tests unitaires de la route POST /query. Appel direct de la fonction avec un pipeline
# factice. On couvre les deux branches : résultats renvoyés, et surtout le CAS D'ERREUR
# (toute exception de recherche -> 500, sans fuite du détail interne).

import pytest
from fastapi import HTTPException

from api.routes.query import query_documents
from models.schemas import QueryRequest, QueryResponse, RetrievedChunk

pytestmark = pytest.mark.asyncio


class FakePipeline:
    def __init__(self, *, results=None, exc: Exception | None = None) -> None:
        self._results = results or []
        self._exc = exc

    async def search(self, query: str):
        if self._exc is not None:
            raise self._exc
        return self._results


async def test_query_returns_reranked_results():
    chunks = [RetrievedChunk(content="Critère : 40 points", score=0.9, source="cctp.pdf")]
    response = await query_documents(QueryRequest(query="critères ?"), FakePipeline(results=chunks))

    assert isinstance(response, QueryResponse)
    assert len(response.results) == 1
    assert response.results[0].content == "Critère : 40 points"
    assert response.results[0].score == 0.9


async def test_query_failure_maps_to_500():
    pipeline = FakePipeline(exc=RuntimeError("Qdrant KO en pleine recherche"))
    with pytest.raises(HTTPException) as exc:
        await query_documents(QueryRequest(query="peu importe"), pipeline)
    assert exc.value.status_code == 500
