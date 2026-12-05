# tests/test_main.py
#
# Tests unitaires de main.py :
#   - /health (M6) : les 3 états — pipeline pas prêt (503), Qdrant injoignable (503), tout OK.
#     Le cas "not_ready" est déjà touché par test_tenders, mais les branches "qdrant
#     unreachable" et "ok" ne le sont pas (le lifespan ne tourne pas sous ASGITransport).
#   - lifespan : initialise app.state.rag_pipeline puis dispose le moteur DB. Tous les
#     constructeurs de modèles ML sont MOCKÉS (aucun chargement de poids réel).

import types

import pytest
from fastapi import Response

import main

pytestmark = pytest.mark.asyncio


class FakePipeline:
    def __init__(self, qdrant_ok: bool = True) -> None:
        self._qdrant_ok = qdrant_ok

    async def vectorstore_health_check(self) -> bool:
        return self._qdrant_ok


def _request(rag_pipeline=None) -> types.SimpleNamespace:
    """Requête factice : seul request.app.state est lu par health_check."""
    state = types.SimpleNamespace()
    if rag_pipeline is not None:
        state.rag_pipeline = rag_pipeline
    return types.SimpleNamespace(app=types.SimpleNamespace(state=state))


# ── /health ──────────────────────────────────────────────────────────────────

async def test_health_degraded_when_pipeline_not_ready():
    response = Response()
    body = await main.health_check(_request(rag_pipeline=None), response)

    assert response.status_code == 503
    assert body == {"status": "degraded", "rag_pipeline": "not_ready"}


async def test_health_degraded_when_qdrant_unreachable():
    response = Response()
    body = await main.health_check(_request(FakePipeline(qdrant_ok=False)), response)

    assert response.status_code == 503
    assert body == {"status": "degraded", "rag_pipeline": "ready", "qdrant": "unreachable"}


async def test_health_ok_when_everything_up():
    response = Response()
    body = await main.health_check(_request(FakePipeline(qdrant_ok=True)), response)

    assert body == {"status": "ok", "rag_pipeline": "ready", "qdrant": "ok"}


# ── lifespan ─────────────────────────────────────────────────────────────────

class _FakeEmbedder:
    def get_embeddings(self):
        return object()


async def test_lifespan_initialises_pipeline_and_disposes_engine(monkeypatch):
    # Tous les modèles ML sont remplacés par des doublures triviales : le lifespan doit
    # câbler le pipeline et le poser sur app.state, sans charger le moindre poids.
    monkeypatch.setattr(main, "DoclingDocumentParser", lambda *a, **k: object())
    monkeypatch.setattr(main, "BgeM3DenseEmbedder", lambda *a, **k: _FakeEmbedder())
    monkeypatch.setattr(main, "Bm25SparseEmbedder", lambda *a, **k: _FakeEmbedder())
    monkeypatch.setattr(main, "BgeCrossEncoderReranker", lambda *a, **k: object())
    monkeypatch.setattr(main, "QdrantVectorStoreProvider", lambda *a, **k: object())

    sentinel = object()
    monkeypatch.setattr(main, "RagPipeline", lambda *a, **k: sentinel)

    disposed = []

    async def _dispose():
        disposed.append(True)

    monkeypatch.setattr(main, "engine", types.SimpleNamespace(dispose=_dispose))

    app = types.SimpleNamespace(state=types.SimpleNamespace())

    async with main.lifespan(app):
        # Pendant la durée de vie : le pipeline est prêt et exposé.
        assert app.state.rag_pipeline is sentinel

    # À la sortie : le moteur DB est libéré.
    assert disposed == [True]
