# tests/integration/test_full_flow.py
#
# Test d'intégration de bout en bout du flux nominal :
#   création tender -> upload document -> vérif Postgres + MinIO + Qdrant -> suppression -> purge.
#
# Nécessite la stack réelle (Postgres/MinIO/Qdrant) et charge les modèles RAG.
# Lancement : pytest -m integration  (voir tests/integration/conftest.py pour le provisioning).

from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from minio.error import S3Error
from qdrant_client import models

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

FIXTURE_PDF = Path(__file__).parent / "fixtures" / "sample.pdf"


def _document_filter(document_id: str) -> models.Filter:
    return models.Filter(
        must=[
            models.FieldCondition(
                key="metadata.document_id",
                match=models.MatchValue(value=document_id),
            )
        ]
    )


async def test_full_flow(integration_stack):
    stack = integration_stack
    from models.tender_file import TenderFile

    pdf_bytes = FIXTURE_PDF.read_bytes()
    transport = ASGITransport(app=stack.app)

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # ── 1. Création de l'appel d'offre ──────────────────────────────────
        resp = await client.post(
            "/api/tenders/",
            json={
                "title": "AO Integration",
                "description": "Description suffisamment longue pour la validation.",
            },
        )
        assert resp.status_code == 201, resp.text
        tender_id = resp.json()["id"]

        # ── 2. Upload du document (Postgres -> MinIO -> Qdrant) ─────────────
        resp = await client.post(
            f"/api/tenders/{tender_id}/files",
            files={"file": ("sample.pdf", pdf_bytes, "application/pdf")},
        )
        assert resp.status_code == 201, resp.text
        file_obj = resp.json()
        file_id = file_obj["id"]
        assert file_obj["status"] == "indexed", file_obj
        assert file_obj["size_bytes"] == len(pdf_bytes)

        # ── 3a. Vérif PostgreSQL ────────────────────────────────────────────
        async with stack.session_factory() as session:
            row = await session.get(TenderFile, file_id)
            assert row is not None
            assert row.tender_id == tender_id
            assert row.status == "indexed"
            assert row.object_key
            object_key = row.object_key

        # ── 3b. Vérif MinIO ─────────────────────────────────────────────────
        stat = stack.minio.stat_object(stack.bucket, object_key)
        assert stat.size == len(pdf_bytes)

        # ── 3c. Vérif Qdrant : recherche filtrée par document_id ────────────
        points, _ = stack.qdrant.scroll(
            collection_name=stack.collection,
            scroll_filter=_document_filter(file_id),
            limit=100,
            with_payload=True,
        )
        assert len(points) >= 1, "aucun chunk indexé pour ce document_id"
        meta = points[0].payload["metadata"]
        assert meta["document_id"] == file_id
        assert meta["tender_id"] == tender_id
        assert "chunk_index" in meta

        # ── 3d. Bonus : recherche sémantique via l'API /query ───────────────
        resp = await client.post("/api/query", json={"query": "exigences techniques du marche"})
        assert resp.status_code == 200, resp.text
        results = resp.json()["results"]
        assert any(r.get("source") == "sample.pdf" for r in results)

        # ── 4. Suppression : purge des 3 systèmes ───────────────────────────
        resp = await client.delete(f"/api/tenders/{tender_id}/files/{file_id}")
        assert resp.status_code == 204, resp.text

        # Postgres : ligne supprimée
        async with stack.session_factory() as session:
            assert await session.get(TenderFile, file_id) is None

        # MinIO : objet supprimé
        with pytest.raises(S3Error):
            stack.minio.stat_object(stack.bucket, object_key)

        # Qdrant : chunks purgés (I4)
        points, _ = stack.qdrant.scroll(
            collection_name=stack.collection,
            scroll_filter=_document_filter(file_id),
            limit=1,
        )
        assert len(points) == 0, "des chunks subsistent dans Qdrant après suppression"


async def test_delete_tender_cascades_to_minio_and_qdrant(integration_stack):
    """
    Supprimer un appel d'offre doit purger les 3 systèmes pour chacun de ses fichiers.

    La cascade Postgres (ORM delete-orphan + ON DELETE CASCADE) ne fait disparaître que les
    lignes tender_files : sans purge explicite, l'objet MinIO et les vecteurs Qdrant restent
    orphelins, sans plus aucun pointeur vers eux.
    """
    stack = integration_stack
    from models.tender_file import TenderFile

    pdf_bytes = FIXTURE_PDF.read_bytes()
    transport = ASGITransport(app=stack.app)

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post(
            "/api/tenders/",
            json={
                "title": "AO Cascade",
                "description": "Description suffisamment longue pour la validation.",
            },
        )
        assert resp.status_code == 201, resp.text
        tender_id = resp.json()["id"]

        resp = await client.post(
            f"/api/tenders/{tender_id}/files",
            files={"file": ("sample.pdf", pdf_bytes, "application/pdf")},
        )
        assert resp.status_code == 201, resp.text
        file_id = resp.json()["id"]
        assert resp.json()["status"] == "indexed", resp.json()

        async with stack.session_factory() as session:
            row = await session.get(TenderFile, file_id)
            assert row is not None
            object_key = row.object_key

        # Pré-condition : le fichier est bien présent dans MinIO et Qdrant.
        stack.minio.stat_object(stack.bucket, object_key)
        points, _ = stack.qdrant.scroll(
            collection_name=stack.collection,
            scroll_filter=_document_filter(file_id),
            limit=1,
        )
        assert len(points) >= 1, "aucun chunk indexé avant la suppression du tender"

        # ── Suppression du TENDER (et non du fichier) ───────────────────────
        resp = await client.delete(f"/api/tenders/{tender_id}")
        assert resp.status_code == 204, resp.text

        # Postgres : la cascade a retiré la ligne du fichier
        async with stack.session_factory() as session:
            assert await session.get(TenderFile, file_id) is None

        # MinIO : l'objet ne doit pas survivre au tender
        with pytest.raises(S3Error):
            stack.minio.stat_object(stack.bucket, object_key)

        # Qdrant : les vecteurs ne doivent pas survivre au tender
        points, _ = stack.qdrant.scroll(
            collection_name=stack.collection,
            scroll_filter=_document_filter(file_id),
            limit=1,
        )
        assert len(points) == 0, "des chunks subsistent dans Qdrant après suppression du tender"
