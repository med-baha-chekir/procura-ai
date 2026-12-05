# tests/integration/conftest.py
#
# Provisionne des ressources DÉDIÉES (isolées de la base/collection/bucket de dev) pour le
# test d'intégration de bout en bout, et les nettoie systématiquement (fixture à `yield`,
# donc teardown exécuté même si le test échoue).
#
#   - Postgres : base séparée `procura_test`, migrée via `alembic upgrade head`.
#   - Qdrant   : collection séparée (suffixe `_test`), créée par le pipeline, supprimée au teardown.
#   - MinIO    : bucket séparé (suffixe `-test`), vidé puis supprimé au teardown.
#
# Les imports lourds (main/providers/torch/docling) sont volontairement locaux aux fixtures :
# ce conftest est importé même lors d'un run unitaire (`pytest`), qui ne doit pas payer le coût
# ni exiger la stack RAG.

import asyncio
import os
import subprocess
import sys
import types
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
TEST_DB_NAME = "procura_test"


async def _create_test_database(settings) -> None:
    """Crée la base de test (idempotent) en se connectant à la base de maintenance `postgres`."""
    import asyncpg

    conn = await asyncpg.connect(
        user=settings.POSTGRES_USER,
        password=settings.POSTGRES_PASSWORD,
        host=settings.POSTGRES_HOST,
        port=settings.POSTGRES_PORT,
        database="postgres",
    )
    try:
        exists = await conn.fetchval("SELECT 1 FROM pg_database WHERE datname = $1", TEST_DB_NAME)
        if not exists:
            await conn.execute(f'CREATE DATABASE "{TEST_DB_NAME}"')
    finally:
        await conn.close()


async def _drop_test_database(settings) -> None:
    """Supprime la base de test (FORCE : coupe les connexions résiduelles, Postgres >= 13)."""
    import asyncpg

    conn = await asyncpg.connect(
        user=settings.POSTGRES_USER,
        password=settings.POSTGRES_PASSWORD,
        host=settings.POSTGRES_HOST,
        port=settings.POSTGRES_PORT,
        database="postgres",
    )
    try:
        await conn.execute(f'DROP DATABASE IF EXISTS "{TEST_DB_NAME}" WITH (FORCE)')
    finally:
        await conn.close()


def _run_migrations_on_test_db() -> None:
    """Applique les migrations Alembic sur la base de test via un sous-processus.

    On surcharge POSTGRES_DB par variable d'environnement : alembic/env.py reconstruit
    DATABASE_URL depuis get_settings(), et les variables d'env priment sur le fichier .env.
    """
    env = {**os.environ, "POSTGRES_DB": TEST_DB_NAME}
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=str(REPO_ROOT),
        env=env,
        check=True,
    )


@pytest.fixture(scope="module")
def integration_stack():
    """Monte la stack de test complète et l'injecte dans l'app, puis nettoie tout au teardown."""
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
    from sqlalchemy.pool import NullPool

    from core.config import get_settings
    from core.database import get_db
    from core.minio_client import get_minio_client
    from qdrant_client import QdrantClient

    settings = get_settings()

    test_collection = f"{settings.QDRANT_RAG_COLLECTION_NAME}_test"
    test_bucket = f"{settings.MINIO_BUCKET_NAME}-test"
    original_bucket = settings.MINIO_BUCKET_NAME

    test_db_url = (
        f"postgresql+asyncpg://{settings.POSTGRES_USER}:{settings.POSTGRES_PASSWORD}"
        f"@{settings.POSTGRES_HOST}:{settings.POSTGRES_PORT}/{TEST_DB_NAME}"
    )

    # ── Postgres : création + migration de la base de test ──────────────────
    asyncio.run(_create_test_database(settings))
    _run_migrations_on_test_db()

    test_engine = create_async_engine(test_db_url, poolclass=NullPool)
    session_factory = async_sessionmaker(bind=test_engine, class_=AsyncSession, expire_on_commit=False)

    # ── MinIO : bucket de test dédié + bascule du singleton settings ────────
    minio = get_minio_client()
    if not minio.bucket_exists(test_bucket):
        minio.make_bucket(test_bucket)
    settings.MINIO_BUCKET_NAME = test_bucket  # FileService lit ce singleton au moment de l'upload

    # ── RAG : pipeline réel branché sur la collection Qdrant de test ────────
    from pipeline.rag_pipeline import RagPipeline
    from providers.embedders.bge_m3_embedder import BgeM3DenseEmbedder
    from providers.embedders.bm25_sparse_embedder import Bm25SparseEmbedder
    from providers.parsers.docling_parser import DoclingDocumentParser
    from providers.rerankers.bge_cross_encoder_reranker import BgeCrossEncoderReranker
    from providers.stores.qdrant_vectorstore import QdrantVectorStoreProvider

    parser = DoclingDocumentParser()
    dense = BgeM3DenseEmbedder(settings.DENSE_EMBEDDING_MODEL, settings.EMBEDDING_DEVICE)
    sparse = Bm25SparseEmbedder(settings.SPARSE_EMBEDDING_MODEL)
    reranker = BgeCrossEncoderReranker(settings.RERANKER_MODEL, settings.RERANK_TOP_N, settings.EMBEDDING_DEVICE)
    vectorstore = QdrantVectorStoreProvider(
        url=settings.QDRANT_URL,
        collection_name=test_collection,
        dense_embeddings=dense.get_embeddings(),
        sparse_embeddings=sparse.get_embeddings(),
    )
    pipeline = RagPipeline(
        parser=parser,
        vectorstore=vectorstore,
        reranker=reranker,
        chunk_size=settings.CHUNK_SIZE,
        chunk_overlap=settings.CHUNK_OVERLAP,
        retrieval_top_k=settings.RETRIEVAL_TOP_K,
    )

    # ── App : injection du pipeline + override de get_db vers la base de test ─
    from main import app

    async def override_get_db():
        async with session_factory() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise

    # L'authentification JWT est testée à part (tests/test_auth.py) : ici on l'emprunte.
    from api.dependencies import get_current_user
    from tests.conftest import FAKE_USER

    app.state.rag_pipeline = pipeline
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = lambda: FAKE_USER

    qdrant_admin = QdrantClient(url=settings.QDRANT_URL)

    stack = types.SimpleNamespace(
        app=app,
        session_factory=session_factory,
        minio=minio,
        bucket=test_bucket,
        qdrant=qdrant_admin,
        collection=test_collection,
    )

    try:
        yield stack
    finally:
        # ── Teardown (toujours exécuté) ─────────────────────────────────────
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_current_user, None)
        if getattr(app.state, "rag_pipeline", None) is pipeline:
            del app.state.rag_pipeline

        try:
            qdrant_admin.delete_collection(test_collection)
        except Exception:
            pass

        try:
            for obj in minio.list_objects(test_bucket, recursive=True):
                minio.remove_object(test_bucket, obj.object_name)
            minio.remove_bucket(test_bucket)
        except Exception:
            pass
        settings.MINIO_BUCKET_NAME = original_bucket

        try:
            asyncio.run(test_engine.dispose())
        except Exception:
            pass
        asyncio.run(_drop_test_database(settings))
