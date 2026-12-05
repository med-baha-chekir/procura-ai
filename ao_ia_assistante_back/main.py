# main.py

import logging
from fastapi import FastAPI, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
from prometheus_fastapi_instrumentator import Instrumentator

from core.config import get_settings
from core.database import engine
from core.logging import configure_logging
from api.router import api_router
from pipeline.rag_pipeline import RagPipeline
from providers.embedders.bge_m3_embedder import BgeM3DenseEmbedder
from providers.embedders.bm25_sparse_embedder import Bm25SparseEmbedder
from providers.llm.ollama_client import OllamaClient
from providers.parsers.docling_parser import DoclingDocumentParser
from providers.rerankers.bge_cross_encoder_reranker import BgeCrossEncoderReranker
from providers.stores.qdrant_vectorstore import QdrantVectorStoreProvider
from services.conversation_store import InMemoryConversationStore

settings = get_settings()
configure_logging(settings.DEBUG)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Le schéma Postgres est géré par Alembic (`alembic upgrade head`), plus par create_all :
    # les migrations sont la source unique de vérité du schéma en dev comme en prod.
    # (La suite de tests provisionne son propre schéma via la fixture conftest, cf. tests/conftest.py.)
    logger.info("Chargement des modèles RAG (BGE-M3, BM25, reranker, Docling)...")
    parser = DoclingDocumentParser()
    dense_embedder = BgeM3DenseEmbedder(settings.DENSE_EMBEDDING_MODEL, settings.EMBEDDING_DEVICE)
    sparse_embedder = Bm25SparseEmbedder(settings.SPARSE_EMBEDDING_MODEL)
    reranker = BgeCrossEncoderReranker(settings.RERANKER_MODEL, settings.RERANK_TOP_N, settings.EMBEDDING_DEVICE)
    vectorstore = QdrantVectorStoreProvider(
        url=settings.QDRANT_URL,
        collection_name=settings.QDRANT_RAG_COLLECTION_NAME,
        dense_embeddings=dense_embedder.get_embeddings(),
        sparse_embeddings=sparse_embedder.get_embeddings(),
    )
    app.state.rag_pipeline = RagPipeline(
        parser=parser,
        vectorstore=vectorstore,
        reranker=reranker,
        chunk_size=settings.CHUNK_SIZE,
        chunk_overlap=settings.CHUNK_OVERLAP,
        retrieval_top_k=settings.RETRIEVAL_TOP_K,
    )
    print(f"  🧠 Pipeline RAG prêt (collection Qdrant '{settings.QDRANT_RAG_COLLECTION_NAME}')")

    # Chat conversationnel : client LLM (Ollama) + store d'état en mémoire.
    # NB : le modèle n'est PAS pullé automatiquement — `ollama pull <modèle>` requis (cf. README).
    # La connexion Ollama n'est vérifiée qu'à l'appel (ensure_available) : l'app démarre même
    # si Ollama est down, seul /api/chat renverra alors 503.
    # DECISION_LLM_SEED = -1 -> None : on laisse Ollama tirer une graine (pas d'options.seed).
    decision_seed = settings.DECISION_LLM_SEED if settings.DECISION_LLM_SEED >= 0 else None
    app.state.ollama_client = OllamaClient(
        settings.OLLAMA_BASE_URL,
        settings.OLLAMA_CHAT_MODEL,
        decision_temperature=settings.DECISION_LLM_TEMPERATURE,
        answer_temperature=settings.ANSWER_LLM_TEMPERATURE,
        decision_seed=decision_seed,
    )
    app.state.conversation_store = InMemoryConversationStore()
    print(f"  💬 Chat prêt (Ollama '{settings.OLLAMA_CHAT_MODEL}' @ {settings.OLLAMA_BASE_URL})")

    print(f"\n✅ {settings.APP_NAME} prêt\n")
    yield
    await app.state.ollama_client.aclose()
    await engine.dispose()


app = FastAPI(
    title=settings.APP_NAME,
    docs_url="/api/docs",
    redoc_url="/api/redoc",
    openapi_url="/api/openapi.json",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router)

# Métriques Prometheus exposées sur /metrics (hors du préfixe /api : non relayé par le nginx du
# frontend, donc invisible depuis le navigateur, et non soumis au JWT pour que Prometheus puisse
# le lire). /health et /metrics eux-mêmes ne sont pas comptés, pour ne pas noyer les vraies requêtes.
Instrumentator(
    excluded_handlers=["/metrics", "/health"],
    should_instrument_requests_inprogress=True,
    inprogress_labels=True,
).instrument(app).expose(app, include_in_schema=False)


@app.get("/health", tags=["Health"])
async def health_check(request: Request, response: Response):
    # Tolère un lifespan pas encore terminé : jamais d'AttributeError, statut dégradé explicite.
    rag_pipeline = getattr(request.app.state, "rag_pipeline", None)
    if rag_pipeline is None:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {"status": "degraded", "rag_pipeline": "not_ready"}

    qdrant_ok = await rag_pipeline.vectorstore_health_check()
    if not qdrant_ok:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {"status": "degraded", "rag_pipeline": "ready", "qdrant": "unreachable"}

    return {"status": "ok", "rag_pipeline": "ready", "qdrant": "ok"}