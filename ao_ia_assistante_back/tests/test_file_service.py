# tests/test_file_service.py
#
# Tests unitaires de FileService : orchestration upload / delete / download à travers
# Postgres + MinIO + RAG. On cible les BRANCHES et CAS D'ERREUR que le flux heureux de
# l'intégration ne couvre pas :
#   - _ingest_rag best-effort : RAG indisponible (status pending) et échec d'ingestion
#     (status index_failed, pas de rollback) ;
#   - 404 sur delete et get_download_url.
#
# Hors-ligne : MinIO et le pipeline RAG sont remplacés par des doublures, mêmes patterns
# que tests/test_tender_cascade.py (pas de nouvelle dépendance de test).

import io

import pytest
import pytest_asyncio
from fastapi import HTTPException, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.datastructures import Headers

from models.tender import Tender
from models.tender_file import TenderFile
from services.file_service import FileService

pytestmark = pytest.mark.asyncio


# ── Doublures ──────────────────────────────────────────────────────────────

class FakeMinio:
    """Client MinIO factice : enregistre put / remove / presign sans I/O réseau."""

    def __init__(self) -> None:
        self.put: list[str] = []
        self.removed: list[str] = []

    def put_object(self, bucket, object_key, data, length, content_type=None):
        self.put.append(object_key)

    def remove_object(self, bucket, object_key):
        self.removed.append(object_key)

    def presigned_get_object(self, bucket, object_key):
        return f"http://minio.test/{bucket}/{object_key}"


class FakeRag:
    """RagPipeline factice : enregistre les ingestions/purges, ou échoue à l'ingestion."""

    def __init__(self, fail_ingest: bool = False) -> None:
        self.ingested: list[str] = []
        self.deleted: list[str] = []
        self._fail_ingest = fail_ingest

    async def ingest_document(self, path, filename, metadata=None):
        if self._fail_ingest:
            raise RuntimeError("Qdrant indisponible pour l'ingestion")
        self.ingested.append(metadata["document_id"])

    async def delete_document(self, document_id):
        self.deleted.append(document_id)


# ── Fixtures ───────────────────────────────────────────────────────────────

@pytest.fixture
def fake_minio(monkeypatch) -> FakeMinio:
    """Neutralise les vrais clients MinIO (get_minio_client() fait un bucket_exists réseau).

    FileService en instancie deux (interne + public) et son StoragePurger un troisième :
    tous pointent sur la même doublure.
    """
    minio = FakeMinio()
    monkeypatch.setattr("services.file_service.get_minio_client", lambda: minio)
    monkeypatch.setattr("services.file_service.get_minio_public_client", lambda: minio)
    monkeypatch.setattr("services.storage_purge.get_minio_client", lambda: minio)
    return minio


@pytest_asyncio.fixture
async def tender_id(db_session: AsyncSession) -> str:
    tender = Tender(title="AO Upload", description="Description suffisamment longue")
    db_session.add(tender)
    await db_session.flush()
    return tender.id


async def _seed_file(db_session: AsyncSession, tender_id: str) -> TenderFile:
    tender_file = TenderFile(
        tender_id=tender_id,
        filename="doc.pdf",
        content_type="application/pdf",
        size_bytes=1024,
        object_key=f"{tender_id}/doc.pdf",
        status="indexed",
    )
    db_session.add(tender_file)
    await db_session.flush()
    return tender_file


def _pdf_upload(name: str = "doc.pdf") -> UploadFile:
    return UploadFile(
        file=io.BytesIO(b"%PDF-1.4 contenu factice"),
        filename=name,
        headers=Headers({"content-type": "application/pdf"}),
    )


# ── upload / _ingest_rag ─────────────────────────────────────────────────────

async def test_upload_indexes_document_on_success(
    db_session: AsyncSession, fake_minio: FakeMinio, tender_id: str
):
    """Chemin nominal : objet poussé dans MinIO, vecteurs ingérés, status=indexed."""
    rag = FakeRag()
    service = FileService(db_session, rag_pipeline=rag)

    tender_file = await service.upload(tender_id, _pdf_upload())

    assert tender_file.status == "indexed"
    assert fake_minio.put == [tender_file.object_key]
    assert rag.ingested == [tender_file.id]


async def test_upload_without_rag_leaves_pending(
    db_session: AsyncSession, fake_minio: FakeMinio, tender_id: str
):
    """RagPipeline indisponible : le fichier est stocké mais laissé en status=pending."""
    service = FileService(db_session, rag_pipeline=None)

    tender_file = await service.upload(tender_id, _pdf_upload())

    assert tender_file.status == "pending"
    assert fake_minio.put == [tender_file.object_key]


async def test_upload_survives_rag_ingest_failure(
    db_session: AsyncSession, fake_minio: FakeMinio, tender_id: str
):
    """Ingestion RAG KO : best-effort, pas de rollback — le fichier reste (status=index_failed)."""
    rag = FakeRag(fail_ingest=True)
    service = FileService(db_session, rag_pipeline=rag)

    tender_file = await service.upload(tender_id, _pdf_upload())

    assert tender_file.status == "index_failed"
    assert fake_minio.put == [tender_file.object_key]  # l'objet MinIO n'est PAS annulé
    assert rag.ingested == []


async def test_upload_unknown_tender_raises_404(
    db_session: AsyncSession, fake_minio: FakeMinio
):
    """Upload sur un tender inexistant : rejeté avant tout stockage."""
    service = FileService(db_session, rag_pipeline=FakeRag())

    with pytest.raises(HTTPException) as exc:
        await service.upload("tender-inexistant", _pdf_upload())

    assert exc.value.status_code == 404
    assert fake_minio.put == []


# ── delete ───────────────────────────────────────────────────────────────────

async def test_delete_purges_rag_minio_and_row(
    db_session: AsyncSession, fake_minio: FakeMinio, tender_id: str
):
    """Suppression nominale : Qdrant purgé, objet MinIO retiré, ligne Postgres supprimée."""
    rag = FakeRag()
    tender_file = await _seed_file(db_session, tender_id)
    service = FileService(db_session, rag_pipeline=rag)

    await service.delete(tender_id, tender_file.id)

    assert rag.deleted == [tender_file.id]
    assert fake_minio.removed == [tender_file.object_key]
    await db_session.flush()
    assert await db_session.get(TenderFile, tender_file.id) is None


async def test_delete_unknown_file_raises_404(
    db_session: AsyncSession, fake_minio: FakeMinio, tender_id: str
):
    """Fichier introuvable pour ce tender : 404, aucune purge déclenchée."""
    service = FileService(db_session, rag_pipeline=FakeRag())

    with pytest.raises(HTTPException) as exc:
        await service.delete(tender_id, "file-inexistant")

    assert exc.value.status_code == 404
    assert fake_minio.removed == []


async def test_delete_rejects_file_of_another_tender(
    db_session: AsyncSession, fake_minio: FakeMinio, tender_id: str
):
    """Le fichier existe mais appartient à un autre tender : 404 (pas de fuite inter-tenant)."""
    other = Tender(title="Autre AO", description="Description suffisamment longue")
    db_session.add(other)
    await db_session.flush()
    tender_file = await _seed_file(db_session, other.id)
    service = FileService(db_session, rag_pipeline=FakeRag())

    with pytest.raises(HTTPException) as exc:
        await service.delete(tender_id, tender_file.id)

    assert exc.value.status_code == 404


# ── get_download_url ─────────────────────────────────────────────────────────

async def test_get_download_url_returns_presigned(
    db_session: AsyncSession, fake_minio: FakeMinio, tender_id: str
):
    tender_file = await _seed_file(db_session, tender_id)
    service = FileService(db_session, rag_pipeline=FakeRag())

    url = await service.get_download_url(tender_id, tender_file.id)

    assert tender_file.object_key in url


async def test_get_download_url_unknown_raises_404(
    db_session: AsyncSession, fake_minio: FakeMinio, tender_id: str
):
    service = FileService(db_session, rag_pipeline=FakeRag())

    with pytest.raises(HTTPException) as exc:
        await service.get_download_url(tender_id, "file-inexistant")

    assert exc.value.status_code == 404
