# tests/test_rag_pipeline.py

import pytest
from langchain_core.callbacks import CallbackManagerForRetrieverRun
from langchain_core.documents import Document
from langchain_core.documents.compressor import BaseDocumentCompressor
from langchain_core.retrievers import BaseRetriever

from pipeline.rag_pipeline import RagPipeline
from providers.base.parser import BaseDocumentParser
from providers.base.reranker import BaseReranker
from providers.base.vectorstore import BaseVectorStoreProvider


class FakeParser(BaseDocumentParser):
    """Parser factice : évite de charger Docling dans les tests unitaires."""

    def __init__(self, documents: list[Document]) -> None:
        self._documents = documents

    def load(self, file_path: str) -> list[Document]:
        return self._documents


class FakeRetriever(BaseRetriever):
    documents: list[Document] = []

    def _get_relevant_documents(
        self, query: str, *, run_manager: CallbackManagerForRetrieverRun
    ) -> list[Document]:
        return self.documents


class FakeCompressor(BaseDocumentCompressor):
    """Compressor factice : évite de charger le cross-encoder dans les tests unitaires."""

    def compress_documents(self, documents, query, callbacks=None):
        return [
            Document(page_content=doc.page_content, metadata={**doc.metadata, "relevance_score": 0.9})
            for doc in documents
        ]


class FakeVectorStore(BaseVectorStoreProvider):
    def __init__(
        self,
        retrieved_documents: list[Document],
        existing_ids: set[str] | None = None,
    ) -> None:
        self.added_chunks: list[Document] = []
        self.deleted_ids: list[str] = []
        self._retriever = FakeRetriever(documents=retrieved_documents)
        # Dédup par document_id (= TenderFile.id), plus par nom de fichier.
        self._existing_ids = existing_ids or set()

    async def add_documents(self, chunks: list[Document]) -> int:
        self.added_chunks.extend(chunks)
        return len(chunks)

    def as_retriever(self, k: int) -> BaseRetriever:
        return self._retriever

    async def health_check(self) -> bool:
        return True

    async def document_exists(self, document_id: str) -> bool:
        return document_id in self._existing_ids

    async def delete_documents(self, document_id: str) -> None:
        self.deleted_ids.append(document_id)


class FakeReranker(BaseReranker):
    def get_compressor(self) -> BaseDocumentCompressor:
        return FakeCompressor()


def _pipeline(parser: FakeParser, vectorstore: FakeVectorStore) -> RagPipeline:
    return RagPipeline(
        parser=parser,
        vectorstore=vectorstore,
        reranker=FakeReranker(),
        chunk_size=1000,
        chunk_overlap=100,
        retrieval_top_k=20,
    )


@pytest.mark.asyncio
async def test_ingest_document_indexes_chunks_with_payload(tmp_path):
    file_path = tmp_path / "doc.pdf"
    file_path.write_bytes(b"dummy")

    documents = [Document(page_content="# Titre\n\nContenu du document.", metadata={})]
    vectorstore = FakeVectorStore(retrieved_documents=[])
    pipeline = _pipeline(FakeParser(documents), vectorstore)

    chunks_indexed = await pipeline.ingest_document(
        str(file_path),
        "doc.pdf",
        metadata={"tender_id": "t-1", "document_id": "d-1"},
    )

    assert chunks_indexed == 1
    meta = vectorstore.added_chunks[0].metadata
    # Payload Qdrant attendu : source + identités métier + index séquentiel (B2).
    assert meta["source"] == "doc.pdf"
    assert meta["tender_id"] == "t-1"
    assert meta["document_id"] == "d-1"
    assert meta["chunk_index"] == 0


@pytest.mark.asyncio
async def test_ingest_document_with_no_chunks_raises():
    vectorstore = FakeVectorStore(retrieved_documents=[])
    pipeline = _pipeline(FakeParser([]), vectorstore)

    with pytest.raises(RuntimeError):
        await pipeline.ingest_document("unused.pdf", "unused.pdf")


@pytest.mark.asyncio
async def test_ingest_document_already_indexed_raises_file_exists_error(tmp_path):
    file_path = tmp_path / "doc.pdf"
    file_path.write_bytes(b"dummy")

    # Dédup par document_id : le document "d-1" est déjà indexé.
    vectorstore = FakeVectorStore(retrieved_documents=[], existing_ids={"d-1"})
    pipeline = _pipeline(
        FakeParser([Document(page_content="# Titre\n\nContenu.", metadata={})]),
        vectorstore,
    )

    with pytest.raises(FileExistsError):
        await pipeline.ingest_document(
            str(file_path),
            "doc.pdf",
            metadata={"tender_id": "t-1", "document_id": "d-1"},
        )

    assert vectorstore.added_chunks == []


@pytest.mark.asyncio
async def test_ingest_document_without_document_id_skips_dedup(tmp_path):
    """Sans document_id (ex. endpoint debug /ingest), la dédup est court-circuitée."""
    file_path = tmp_path / "doc.pdf"
    file_path.write_bytes(b"dummy")

    # existing_ids non vide, mais aucun document_id fourni -> pas de FileExistsError.
    vectorstore = FakeVectorStore(retrieved_documents=[], existing_ids={"doc.pdf"})
    pipeline = _pipeline(
        FakeParser([Document(page_content="# Titre\n\nContenu.", metadata={})]),
        vectorstore,
    )

    chunks_indexed = await pipeline.ingest_document(str(file_path), "doc.pdf")

    assert chunks_indexed == 1


@pytest.mark.asyncio
async def test_delete_document_purges_vectorstore():
    vectorstore = FakeVectorStore(retrieved_documents=[])
    pipeline = _pipeline(FakeParser([]), vectorstore)

    await pipeline.delete_document("d-1")

    assert vectorstore.deleted_ids == ["d-1"]


@pytest.mark.asyncio
async def test_search_returns_reranked_chunks():
    retrieved = [Document(page_content="Critère de notation : 40 points", metadata={"source": "cctp.pdf"})]
    vectorstore = FakeVectorStore(retrieved_documents=retrieved)
    pipeline = _pipeline(FakeParser([]), vectorstore)

    results = await pipeline.search("quels sont les critères de notation ?")

    assert len(results) == 1
    assert results[0].content == "Critère de notation : 40 points"
    assert results[0].score == 0.9
    assert results[0].source == "cctp.pdf"


class _CapturingVectorStore(FakeVectorStore):
    """Capture les appels à as_retriever pour vérifier la propagation du filtre tender_id."""

    def __init__(self, retrieved_documents: list[Document]) -> None:
        super().__init__(retrieved_documents=retrieved_documents)
        self.as_retriever_calls: list[tuple[int, str | None]] = []

    def as_retriever(self, k: int, tender_id: str | None = None) -> BaseRetriever:
        self.as_retriever_calls.append((k, tender_id))
        return super().as_retriever(k)


@pytest.mark.asyncio
async def test_search_without_tender_id_does_not_filter():
    vectorstore = _CapturingVectorStore([Document(page_content="x", metadata={"source": "a.pdf"})])
    pipeline = _pipeline(FakeParser([]), vectorstore)

    await pipeline.search("q")

    # tender_id None : as_retriever appelé sans le kwarg (compat. avec le comportement d'origine).
    assert vectorstore.as_retriever_calls == [(20, None)]


@pytest.mark.asyncio
async def test_search_with_tender_id_forwards_filter():
    vectorstore = _CapturingVectorStore([Document(page_content="x", metadata={"source": "a.pdf"})])
    pipeline = _pipeline(FakeParser([]), vectorstore)

    await pipeline.search("q", tender_id="t-42")

    assert vectorstore.as_retriever_calls == [(20, "t-42")]
