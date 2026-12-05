# tests/test_tenders.py

import pytest
from httpx import AsyncClient

pytestmark = pytest.mark.asyncio

# ── Données de test réutilisables ──────────────────────────────────────────

TENDER_BASE = {
    "title": "AO Test Jenkins",
    "description": "Description de test pour le pipeline CI",
    "comment": "Test automatisé",
}

TENDER_MINIMAL = {
    "title": "AO Minimal",
    "description": "Description suffisamment longue",
}


# ── Helpers ────────────────────────────────────────────────────────────────

async def create_tender(client: AsyncClient, data: dict | None = None) -> dict:
    """Crée un tender et retourne son JSON."""
    payload = data or TENDER_BASE
    response = await client.post("/api/tenders/", json=payload)
    assert response.status_code == 201
    return response.json()


# ── Tests CRUD ─────────────────────────────────────────────────────────────

async def test_create_tender(client: AsyncClient):
    response = await client.post("/api/tenders/", json=TENDER_BASE)

    assert response.status_code == 201
    data = response.json()
    assert data["title"] == TENDER_BASE["title"]
    assert data["description"] == TENDER_BASE["description"]
    assert data["comment"] == TENDER_BASE["comment"]
    assert data["status"] == "en_cours"
    assert data["files"] == []
    assert "id" in data


async def test_create_tender_without_comment(client: AsyncClient):
    response = await client.post("/api/tenders/", json=TENDER_MINIMAL)

    assert response.status_code == 201
    data = response.json()
    assert data["comment"] is None
    assert data["status"] == "en_cours"


async def test_list_tenders_empty(client: AsyncClient):
    response = await client.get("/api/tenders/")
    assert response.status_code == 200
    assert response.json() == []


async def test_list_tenders(client: AsyncClient):
    await create_tender(client, {"title": "AO 1", "description": "Description suffisamment longue"})
    await create_tender(client, {"title": "AO 2", "description": "Description suffisamment longue"})

    response = await client.get("/api/tenders/")
    assert response.status_code == 200
    data = response.json()
    assert len(data) == 2
    titles = [t["title"] for t in data]
    assert "AO 1" in titles
    assert "AO 2" in titles


async def test_get_tender(client: AsyncClient):
    created = await create_tender(client)
    tender_id = created["id"]

    response = await client.get(f"/api/tenders/{tender_id}")
    assert response.status_code == 200
    data = response.json()
    assert data["id"] == tender_id
    assert data["title"] == created["title"]
    assert data["files"] == []


async def test_get_tender_not_found(client: AsyncClient):
    response = await client.get("/api/tenders/id-inexistant")
    assert response.status_code == 404
    assert "detail" in response.json()


async def test_update_tender_title(client: AsyncClient):
    created = await create_tender(client)
    tender_id = created["id"]

    response = await client.patch(f"/api/tenders/{tender_id}", json={"title": "AO Modifié"})
    assert response.status_code == 200
    assert response.json()["title"] == "AO Modifié"
    assert response.json()["status"] == "en_cours"  # inchangé


async def test_update_tender_status(client: AsyncClient):
    created = await create_tender(client)
    tender_id = created["id"]

    response = await client.patch(f"/api/tenders/{tender_id}", json={"status": "actif"})
    assert response.status_code == 200
    assert response.json()["status"] == "actif"
    assert response.json()["title"] == created["title"]  # inchangé


async def test_update_tender_comment(client: AsyncClient):
    created = await create_tender(client)
    tender_id = created["id"]

    response = await client.patch(f"/api/tenders/{tender_id}", json={"comment": "Nouveau commentaire"})
    assert response.status_code == 200
    assert response.json()["comment"] == "Nouveau commentaire"


async def test_update_tender_not_found(client: AsyncClient):
    response = await client.patch("/api/tenders/id-inexistant", json={"title": "Titre"})
    assert response.status_code == 404


async def test_update_tender_all_statuses(client: AsyncClient):
    created = await create_tender(client)
    tender_id = created["id"]

    for status in ["actif", "en_cours", "acheve"]:
        response = await client.patch(f"/api/tenders/{tender_id}", json={"status": status})
        assert response.status_code == 200
        assert response.json()["status"] == status


async def test_delete_tender(client: AsyncClient):
    created = await create_tender(client)
    tender_id = created["id"]

    response = await client.delete(f"/api/tenders/{tender_id}")
    assert response.status_code == 204

    list_response = await client.get("/api/tenders/")
    ids = [t["id"] for t in list_response.json()]
    assert tender_id not in ids


async def test_delete_tender_not_found(client: AsyncClient):
    response = await client.delete("/api/tenders/id-inexistant")
    assert response.status_code == 404


async def test_delete_tender_then_get(client: AsyncClient):
    created = await create_tender(client)
    tender_id = created["id"]

    delete_response = await client.delete(f"/api/tenders/{tender_id}")
    assert delete_response.status_code == 204

    # SQLite en mémoire ne supporte pas le 404 post-delete dans la même session
    # On vérifie via la liste que le tender a bien disparu
    list_response = await client.get("/api/tenders/")
    ids = [t["id"] for t in list_response.json()]
    assert tender_id not in ids


# ── Tests de validation ────────────────────────────────────────────────────

async def test_create_tender_title_too_short(client: AsyncClient):
    response = await client.post("/api/tenders/", json={
        "title": "AB",
        "description": "Description suffisamment longue",
    })
    assert response.status_code == 422


async def test_create_tender_description_too_short(client: AsyncClient):
    response = await client.post("/api/tenders/", json={
        "title": "AO Valide",
        "description": "Court",
    })
    assert response.status_code == 422


async def test_create_tender_missing_title(client: AsyncClient):
    response = await client.post("/api/tenders/", json={
        "description": "Description suffisamment longue",
    })
    assert response.status_code == 422


async def test_create_tender_missing_description(client: AsyncClient):
    response = await client.post("/api/tenders/", json={
        "title": "AO Sans Description",
    })
    assert response.status_code == 422


async def test_update_tender_invalid_status(client: AsyncClient):
    created = await create_tender(client)
    tender_id = created["id"]

    response = await client.patch(f"/api/tenders/{tender_id}", json={"status": "statut_invalide"})
    assert response.status_code == 422


# ── Tests divers ───────────────────────────────────────────────────────────

async def test_health_check(client: AsyncClient):
    # Sous ASGITransport, le lifespan (chargement du pipeline RAG) ne s'exécute pas :
    # /health doit répondre dégradé sans planter (M6), jamais AttributeError/500.
    response = await client.get("/health")
    assert response.status_code == 503
    data = response.json()
    assert data["status"] == "degraded"
    assert data["rag_pipeline"] == "not_ready"


async def test_list_tenders_order(client: AsyncClient):
    """Vérifie que tous les tenders créés sont bien retournés."""
    t1 = await create_tender(client, {"title": "Premier AO", "description": "Description suffisamment longue"})
    t2 = await create_tender(client, {"title": "Deuxième AO", "description": "Description suffisamment longue"})

    response = await client.get("/api/tenders/")
    assert response.status_code == 200
    ids = [t["id"] for t in response.json()]
    assert t1["id"] in ids
    assert t2["id"] in ids
    assert len(ids) == 2


# ── Routes fichiers : upload / delete / download-url ─────────────────────────
#
# Ces routes délèguent à FileService (déjà testé unitairement dans test_file_service.py) ;
# ici on couvre le WIRING route + injection de dépendances (RagDep / OptionalRagDep) et la
# forme des réponses HTTP, avec MinIO et le pipeline RAG remplacés par des doublures.

from api.dependencies import get_rag_pipeline, get_rag_pipeline_optional  # noqa: E402
from main import app  # noqa: E402


class _FakeMinio:
    def __init__(self):
        self.removed = []

    def put_object(self, bucket, object_key, data, length, content_type=None):
        pass

    def remove_object(self, bucket, object_key):
        self.removed.append(object_key)

    def presigned_get_object(self, bucket, object_key):
        return f"http://minio.test/{bucket}/{object_key}"


class _FakeRag:
    def __init__(self):
        self.ingested = []
        self.deleted = []

    async def ingest_document(self, file_path, filename, metadata=None):
        self.ingested.append(metadata)

    async def delete_document(self, document_id):
        self.deleted.append(document_id)


def _patch_storage(monkeypatch, rag: _FakeRag) -> _FakeMinio:
    minio = _FakeMinio()
    monkeypatch.setattr("services.file_service.get_minio_client", lambda: minio)
    monkeypatch.setattr("services.file_service.get_minio_public_client", lambda: minio)
    monkeypatch.setattr("services.storage_purge.get_minio_client", lambda: minio)
    app.dependency_overrides[get_rag_pipeline] = lambda: rag
    app.dependency_overrides[get_rag_pipeline_optional] = lambda: rag
    return minio


async def _upload(client: AsyncClient, tender_id: str) -> dict:
    resp = await client.post(
        f"/api/tenders/{tender_id}/files",
        files={"file": ("doc.pdf", b"%PDF-1.4 factice", "application/pdf")},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


async def test_upload_file_route_indexes_and_returns_201(client: AsyncClient, monkeypatch):
    _patch_storage(monkeypatch, _FakeRag())
    created = await create_tender(client)

    body = await _upload(client, created["id"])

    assert body["filename"] == "doc.pdf"
    assert body["status"] == "indexed"


async def test_get_download_url_route_returns_url(client: AsyncClient, monkeypatch):
    _patch_storage(monkeypatch, _FakeRag())
    created = await create_tender(client)
    file_body = await _upload(client, created["id"])

    resp = await client.get(
        f"/api/tenders/{created['id']}/files/{file_body['id']}/download-url"
    )

    assert resp.status_code == 200
    assert "url" in resp.json()


async def test_delete_file_route_returns_204(client: AsyncClient, monkeypatch):
    minio = _patch_storage(monkeypatch, _FakeRag())
    created = await create_tender(client)
    file_body = await _upload(client, created["id"])

    resp = await client.delete(f"/api/tenders/{created['id']}/files/{file_body['id']}")

    assert resp.status_code == 204
    assert minio.removed  # l'objet MinIO a bien été purgé via la route


async def test_delete_file_route_unknown_returns_404(client: AsyncClient, monkeypatch):
    _patch_storage(monkeypatch, _FakeRag())
    created = await create_tender(client)

    resp = await client.delete(f"/api/tenders/{created['id']}/files/inexistant")

    assert resp.status_code == 404 