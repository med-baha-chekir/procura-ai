# tests/test_qdrant_vectorstore.py
#
# Tests unitaires de QdrantVectorStoreProvider. Le __init__ ouvre une vraie connexion
# Qdrant (QdrantClient + _ensure_collection réseau) : on l'ESQUIVE via __new__ et on injecte
# un client factice, pour tester la logique métier hors-ligne :
#   - dédup (document_exists, I3) : branches "trouvé" / "absent" ;
#   - purge (delete_documents, I4) : filtre par document_id ;
#   - health_check : branche d'échec (exception -> False) ;
#   - _ensure_collection / _ensure_payload_indexes : création vs idempotence.
#
# Aucune nouvelle dépendance : simple doublure maison, même esprit que les fakes existants.

import pytest

from langchain_core.documents import Document

from providers.stores.qdrant_vectorstore import (
    QdrantVectorStoreProvider,
    DOCUMENT_ID_PAYLOAD_KEY,
    TENDER_ID_PAYLOAD_KEY,
)

pytestmark = pytest.mark.asyncio


# ── Doublure client Qdrant ───────────────────────────────────────────────────

class FakeQdrantClient:
    def __init__(
        self,
        *,
        exists: bool = True,
        scroll_points: list | None = None,
        get_collections_raises: bool = False,
        create_index_raises: bool = False,
    ) -> None:
        self._exists = exists
        self._scroll_points = [] if scroll_points is None else scroll_points
        self._get_collections_raises = get_collections_raises
        self._create_index_raises = create_index_raises
        self.created_collection = False
        self.created_indexes: list[str] = []
        self.deleted: list[dict] = []
        self.scrolled: list[dict] = []

    def collection_exists(self, collection_name):
        return self._exists

    def create_collection(self, **kwargs):
        self.created_collection = True

    def create_payload_index(self, **kwargs):
        if self._create_index_raises:
            raise RuntimeError("index déjà présent")
        self.created_indexes.append(kwargs.get("field_name"))

    def scroll(self, **kwargs):
        self.scrolled.append(kwargs)
        return (self._scroll_points, None)

    def delete(self, **kwargs):
        self.deleted.append(kwargs)

    def get_collections(self):
        if self._get_collections_raises:
            raise RuntimeError("Qdrant injoignable")
        return object()


def _provider(client: FakeQdrantClient) -> QdrantVectorStoreProvider:
    """Instancie le provider SANS passer par __init__ (pas de connexion réseau)."""
    provider = QdrantVectorStoreProvider.__new__(QdrantVectorStoreProvider)
    # FakeQdrantClient est un double de test (pas un vrai QdrantClient) : il n'expose que
    # les méthodes réellement utilisées ici. On ignore l'incompatibilité de type assumée.
    provider._client = client  # type: ignore[assignment]
    provider._collection_name = "rag_chunks"
    return provider


# ── dédup : document_exists (I3) ─────────────────────────────────────────────

async def test_document_exists_true_when_points_found():
    provider = _provider(FakeQdrantClient(scroll_points=[object()]))
    assert await provider.document_exists("d-1") is True


async def test_document_exists_false_when_no_points():
    provider = _provider(FakeQdrantClient(scroll_points=[]))
    assert await provider.document_exists("d-1") is False


async def test_document_exists_filters_on_document_id():
    client = FakeQdrantClient(scroll_points=[])
    provider = _provider(client)

    await provider.document_exists("d-42")

    scroll_filter = client.scrolled[0]["scroll_filter"]
    condition = scroll_filter.must[0]
    assert condition.key == DOCUMENT_ID_PAYLOAD_KEY
    assert condition.match.value == "d-42"


# ── purge : delete_documents (I4) ────────────────────────────────────────────

async def test_delete_documents_targets_matching_document_id():
    client = FakeQdrantClient()
    provider = _provider(client)

    await provider.delete_documents("d-7")

    assert len(client.deleted) == 1
    selector = client.deleted[0]["points_selector"]
    condition = selector.filter.must[0]
    assert condition.key == DOCUMENT_ID_PAYLOAD_KEY
    assert condition.match.value == "d-7"


# ── add_documents ────────────────────────────────────────────────────────────

async def test_add_documents_returns_indexed_count():
    client = FakeQdrantClient()
    provider = _provider(client)

    class _FakeStore:
        def add_documents(self, chunks):
            return ["id-a", "id-b", "id-c"]  # 3 ids renvoyés par Qdrant

    provider._vectorstore = _FakeStore()

    count = await provider.add_documents([Document(page_content="x", metadata={})])
    assert count == 3


# ── as_retriever : filtre tender_id ──────────────────────────────────────────

class _CapturingStore:
    """Capture les search_kwargs passés à as_retriever du vectorstore LangChain sous-jacent."""

    def __init__(self) -> None:
        self.search_kwargs: dict | None = None

    def as_retriever(self, search_kwargs):
        self.search_kwargs = search_kwargs
        return "retriever-sentinel"


def test_as_retriever_without_tender_id_omits_filter():
    provider = _provider(FakeQdrantClient())
    store = _CapturingStore()
    provider._vectorstore = store  # type: ignore[assignment]

    result = provider.as_retriever(7)

    assert result == "retriever-sentinel"
    assert store.search_kwargs == {"k": 7}


def test_as_retriever_with_tender_id_builds_filter():
    provider = _provider(FakeQdrantClient())
    store = _CapturingStore()
    provider._vectorstore = store  # type: ignore[assignment]

    provider.as_retriever(7, tender_id="t-9")

    assert store.search_kwargs is not None
    assert store.search_kwargs["k"] == 7
    condition = store.search_kwargs["filter"].must[0]
    assert condition.key == TENDER_ID_PAYLOAD_KEY
    assert condition.match.value == "t-9"


# ── health_check : branche d'échec ───────────────────────────────────────────

async def test_health_check_returns_true_when_reachable():
    provider = _provider(FakeQdrantClient(get_collections_raises=False))
    assert await provider.health_check() is True


async def test_health_check_returns_false_on_exception():
    """Qdrant injoignable : health_check log et renvoie False, ne propage jamais."""
    provider = _provider(FakeQdrantClient(get_collections_raises=True))
    assert await provider.health_check() is False


# ── _ensure_collection / _ensure_payload_indexes ─────────────────────────────

def test_ensure_collection_creates_when_absent():
    client = FakeQdrantClient(exists=False)
    provider = _provider(client)

    provider._ensure_collection()

    assert client.created_collection is True
    assert client.created_indexes == [DOCUMENT_ID_PAYLOAD_KEY, "metadata.tender_id"]


def test_ensure_collection_skips_creation_when_present():
    client = FakeQdrantClient(exists=True)
    provider = _provider(client)

    provider._ensure_collection()

    assert client.created_collection is False
    # Les index de payload sont (ré)assurés même sur une collection préexistante.
    assert client.created_indexes == [DOCUMENT_ID_PAYLOAD_KEY, "metadata.tender_id"]


def test_ensure_payload_indexes_is_idempotent_on_existing_index():
    """create_payload_index qui lève (index déjà là) est avalé : pas d'exception propagée."""
    client = FakeQdrantClient(create_index_raises=True)
    provider = _provider(client)

    provider._ensure_payload_indexes()  # ne doit pas lever

    assert client.created_indexes == []
