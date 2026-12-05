# tests/test_ingestion.py
#
# Tests unitaires de la route POST /ingest (endpoint debug). On appelle la fonction de route
# directement avec un pipeline factice — pas besoin du client HTTP ni du montage conditionnel
# (dev-only) du router. Cœur du test : le MAPPING exception pipeline -> code HTTP, seul
# comportement propre à la route (le chemin heureux est déjà couvert par l'intégration).
#
#   FileExistsError -> 409 | ValueError -> 400 | RuntimeError -> 422 | Exception -> 500

import io

import pytest
from fastapi import HTTPException
from starlette.datastructures import Headers, UploadFile

from api.routes.ingestion import ingest_document
from models.schemas import IngestResponse

pytestmark = pytest.mark.asyncio


class FakePipeline:
    def __init__(self, *, result: int = 3, exc: Exception | None = None) -> None:
        self._result = result
        self._exc = exc

    async def ingest_document(self, file_path, filename, metadata=None):
        if self._exc is not None:
            raise self._exc
        return self._result


def _pdf_upload(name: str = "doc.pdf") -> UploadFile:
    return UploadFile(
        file=io.BytesIO(b"%PDF-1.4 contenu factice"),
        filename=name,
        headers=Headers({"content-type": "application/pdf"}),
    )


async def test_ingest_success_returns_response():
    response = await ingest_document(FakePipeline(result=5), _pdf_upload())
    assert isinstance(response, IngestResponse)
    assert response.filename == "doc.pdf"
    assert response.chunks_indexed == 5


async def test_ingest_duplicate_document_maps_to_409():
    pipeline = FakePipeline(exc=FileExistsError("déjà indexé"))
    with pytest.raises(HTTPException) as exc:
        await ingest_document(pipeline, _pdf_upload())
    assert exc.value.status_code == 409


async def test_ingest_value_error_maps_to_400():
    pipeline = FakePipeline(exc=ValueError("format non supporté"))
    with pytest.raises(HTTPException) as exc:
        await ingest_document(pipeline, _pdf_upload())
    assert exc.value.status_code == 400


async def test_ingest_runtime_error_maps_to_422():
    pipeline = FakePipeline(exc=RuntimeError("contenu vide"))
    with pytest.raises(HTTPException) as exc:
        await ingest_document(pipeline, _pdf_upload())
    assert exc.value.status_code == 422


async def test_ingest_unexpected_error_maps_to_500():
    pipeline = FakePipeline(exc=KeyError("bug inattendu"))
    with pytest.raises(HTTPException) as exc:
        await ingest_document(pipeline, _pdf_upload())
    assert exc.value.status_code == 500
