# tests/test_tender_cascade.py
#
# Couvre la purge des artefacts lors de la suppression d'un appel d'offre.
#
# La cascade (ORM delete-orphan + ON DELETE CASCADE) ne nettoie que Postgres : sans purge
# explicite dans TenderService.delete(), les objets MinIO et les vecteurs Qdrant restent
# orphelins — personne n'appelle FileService.delete() sur ce chemin.
#
# Tests hors-ligne : MinIO et le pipeline RAG sont remplacés par des doublures.

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from api.dependencies import get_rag_pipeline_optional
from main import app
from models.tender import Tender
from models.tender_file import TenderFile

pytestmark = pytest.mark.asyncio


# ── Doublures ──────────────────────────────────────────────────────────────

class FakeMinio:
    """Client MinIO factice : enregistre les object_key retirés, ou échoue à la demande."""

    def __init__(self, fail_on: set[str] | None = None) -> None:
        self.removed: list[str] = []
        self._fail_on = fail_on or set()

    def remove_object(self, bucket: str, object_key: str) -> None:
        if object_key in self._fail_on:
            raise OSError(f"MinIO indisponible pour '{object_key}'")
        self.removed.append(object_key)


class FakeRag:
    """RagPipeline factice : enregistre les document_id purgés, ou échoue à la demande."""

    def __init__(self, fail_on: set[str] | None = None) -> None:
        self.deleted: list[str] = []
        self._fail_on = fail_on or set()

    async def delete_document(self, document_id: str) -> None:
        if document_id in self._fail_on:
            raise RuntimeError(f"Qdrant indisponible pour '{document_id}'")
        self.deleted.append(document_id)


# ── Fixtures ───────────────────────────────────────────────────────────────

@pytest.fixture
def fake_minio(monkeypatch) -> FakeMinio:
    """Neutralise le vrai client MinIO (get_minio_client() fait un bucket_exists réseau)."""
    minio = FakeMinio()
    monkeypatch.setattr("services.storage_purge.get_minio_client", lambda: minio)
    return minio


@pytest.fixture
def seed(db_session: AsyncSession):
    """Crée un tender + ses fichiers, puis détache tout pour forcer un rechargement propre."""

    async def _seed(file_count: int = 1) -> tuple[str, list[tuple[str, str]]]:
        tender = Tender(title="AO Cascade", description="Description suffisamment longue")
        db_session.add(tender)
        await db_session.flush()

        files = []
        for index in range(file_count):
            tender_file = TenderFile(
                tender_id=tender.id,
                filename=f"doc{index}.pdf",
                content_type="application/pdf",
                size_bytes=1024,
                object_key=f"{tender.id}/doc{index}.pdf",
                status="indexed",
            )
            db_session.add(tender_file)
            files.append(tender_file)
        await db_session.flush()

        identifiers = [(f.id, f.object_key) for f in files]
        tender_id = tender.id

        # Les lignes ont été insérées sans passer par tender.files : on vide la session pour
        # que la requête recharge la relation depuis la base, comme le ferait une vraie requête.
        db_session.expunge_all()
        return tender_id, identifiers

    return _seed


def _use_rag(rag: FakeRag | None) -> None:
    """Injecte le pipeline RAG vu par la route (None = Qdrant indisponible)."""
    app.dependency_overrides[get_rag_pipeline_optional] = lambda: rag


# ── Tests ──────────────────────────────────────────────────────────────────

async def test_delete_tender_purges_qdrant_and_minio(
    client: AsyncClient, db_session: AsyncSession, fake_minio: FakeMinio, seed
):
    """Le cas du bug : supprimer un tender doit purger MinIO et Qdrant, pas seulement Postgres."""
    tender_id, [(file_id, object_key)] = await seed(file_count=1)
    rag = FakeRag()
    _use_rag(rag)

    response = await client.delete(f"/api/tenders/{tender_id}")
    assert response.status_code == 204

    assert rag.deleted == [file_id], "les vecteurs Qdrant n'ont pas été purgés"
    assert fake_minio.removed == [object_key], "l'objet MinIO n'a pas été purgé"

    await db_session.flush()
    assert await db_session.get(TenderFile, file_id) is None
    assert await db_session.get(Tender, tender_id) is None


async def test_delete_tender_purges_every_file(
    client: AsyncClient, fake_minio: FakeMinio, seed
):
    tender_id, identifiers = await seed(file_count=3)
    rag = FakeRag()
    _use_rag(rag)

    response = await client.delete(f"/api/tenders/{tender_id}")
    assert response.status_code == 204

    assert sorted(rag.deleted) == sorted(file_id for file_id, _ in identifiers)
    assert sorted(fake_minio.removed) == sorted(key for _, key in identifiers)


async def test_delete_tender_survives_qdrant_failure(
    client: AsyncClient, db_session: AsyncSession, fake_minio: FakeMinio, seed
):
    """Purge Qdrant KO sur un fichier : les autres fichiers et le tender partent quand même."""
    tender_id, identifiers = await seed(file_count=2)
    failing_id = identifiers[0][0]
    rag = FakeRag(fail_on={failing_id})
    _use_rag(rag)

    response = await client.delete(f"/api/tenders/{tender_id}")
    assert response.status_code == 204

    # Le fichier suivant est bien purgé malgré l'échec du premier.
    assert rag.deleted == [identifiers[1][0]]
    # MinIO n'est pas sacrifié par l'échec Qdrant : les deux objets sont retirés.
    assert sorted(fake_minio.removed) == sorted(key for _, key in identifiers)

    await db_session.flush()
    assert await db_session.get(Tender, tender_id) is None


async def test_delete_tender_survives_minio_failure(
    client: AsyncClient, db_session: AsyncSession, monkeypatch, seed
):
    """Purge MinIO KO sur un fichier : on assume l'orphelin, le tender part quand même."""
    tender_id, identifiers = await seed(file_count=2)
    failing_key = identifiers[0][1]
    minio = FakeMinio(fail_on={failing_key})
    monkeypatch.setattr("services.storage_purge.get_minio_client", lambda: minio)
    rag = FakeRag()
    _use_rag(rag)

    response = await client.delete(f"/api/tenders/{tender_id}")
    assert response.status_code == 204

    assert minio.removed == [identifiers[1][1]]
    assert sorted(rag.deleted) == sorted(file_id for file_id, _ in identifiers)

    await db_session.flush()
    assert await db_session.get(Tender, tender_id) is None


async def test_delete_tender_without_rag_pipeline_still_purges_minio(
    client: AsyncClient, db_session: AsyncSession, fake_minio: FakeMinio, seed
):
    """Pipeline RAG indisponible (app.state vide) : MinIO est purgé, la suppression aboutit."""
    tender_id, [(_, object_key)] = await seed(file_count=1)
    _use_rag(None)

    response = await client.delete(f"/api/tenders/{tender_id}")
    assert response.status_code == 204

    assert fake_minio.removed == [object_key]

    await db_session.flush()
    assert await db_session.get(Tender, tender_id) is None


async def test_delete_tender_without_files_skips_purge(
    client: AsyncClient, fake_minio: FakeMinio, seed
):
    tender_id, _ = await seed(file_count=0)
    rag = FakeRag()
    _use_rag(rag)

    response = await client.delete(f"/api/tenders/{tender_id}")
    assert response.status_code == 204

    assert fake_minio.removed == []
    assert rag.deleted == []
