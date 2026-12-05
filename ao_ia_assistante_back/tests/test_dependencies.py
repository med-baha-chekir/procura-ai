# tests/test_dependencies.py
#
# Tests unitaires des dépendances FastAPI d'accès au pipeline RAG. Elles encodent un contrat
# clé (strict vs tolérant), jamais exécuté par les tests existants qui les OVERRIDENT :
#   - get_rag_pipeline          : renvoie le singleton, lève si absent (route qui EXIGE le RAG) ;
#   - get_rag_pipeline_optional : renvoie None si absent (route best-effort, jamais bloquée).

import types

import pytest
from fastapi import HTTPException

from api.dependencies import get_rag_pipeline, get_rag_pipeline_optional


def _request(with_pipeline: bool):
    state = types.SimpleNamespace()
    sentinel = object()
    if with_pipeline:
        state.rag_pipeline = sentinel
    return types.SimpleNamespace(app=types.SimpleNamespace(state=state)), sentinel


def test_get_rag_pipeline_returns_singleton():
    request, sentinel = _request(with_pipeline=True)
    assert get_rag_pipeline(request) is sentinel


def test_get_rag_pipeline_raises_when_absent():
    request, _ = _request(with_pipeline=False)
    with pytest.raises(HTTPException) as exc_info:
        get_rag_pipeline(request)
    assert exc_info.value.status_code == 503
    assert exc_info.value.detail == "Pipeline RAG non prêt."


def test_get_rag_pipeline_optional_returns_singleton():
    request, sentinel = _request(with_pipeline=True)
    assert get_rag_pipeline_optional(request) is sentinel


def test_get_rag_pipeline_optional_returns_none_when_absent():
    request, _ = _request(with_pipeline=False)
    assert get_rag_pipeline_optional(request) is None
