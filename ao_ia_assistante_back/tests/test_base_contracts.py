# tests/test_base_contracts.py
#
# Couvre les corps `raise NotImplementedError` des interfaces abstraites (providers/base/*).
# Valeur volontairement modeste mais réelle : garantit que les stubs abstraits LÈVENT bien
# (au lieu de renvoyer None silencieusement si quelqu'un retirait le `raise` un jour). Un
# seul fichier pour les 4 ABCs — pas de test métier ici, juste le contrat.

import pytest
from langchain_core.documents import Document

from providers.base.embedder import BaseDenseEmbedder, BaseSparseEmbedder
from providers.base.parser import BaseDocumentParser
from providers.base.reranker import BaseReranker
from providers.base.vectorstore import BaseVectorStoreProvider

pytestmark = pytest.mark.asyncio


# Sous-classes minimales qui délèguent au corps abstrait via super().

class _Parser(BaseDocumentParser):
    def load(self, file_path):
        return super().load(file_path)


class _DenseEmbedder(BaseDenseEmbedder):
    def get_embeddings(self):
        return super().get_embeddings()


class _SparseEmbedder(BaseSparseEmbedder):
    def get_embeddings(self):
        return super().get_embeddings()


class _Reranker(BaseReranker):
    def get_compressor(self):
        return super().get_compressor()


class _VectorStore(BaseVectorStoreProvider):
    async def add_documents(self, chunks):
        return await super().add_documents(chunks)

    def as_retriever(self, k):
        return super().as_retriever(k)

    async def document_exists(self, document_id):
        return await super().document_exists(document_id)

    async def delete_documents(self, document_id):
        return await super().delete_documents(document_id)

    async def health_check(self):
        return await super().health_check()


def test_parser_load_is_abstract():
    with pytest.raises(NotImplementedError):
        _Parser().load("x.pdf")


def test_dense_embedder_get_embeddings_is_abstract():
    with pytest.raises(NotImplementedError):
        _DenseEmbedder().get_embeddings()


def test_sparse_embedder_get_embeddings_is_abstract():
    with pytest.raises(NotImplementedError):
        _SparseEmbedder().get_embeddings()


def test_reranker_get_compressor_is_abstract():
    with pytest.raises(NotImplementedError):
        _Reranker().get_compressor()


async def test_vectorstore_add_documents_is_abstract():
    with pytest.raises(NotImplementedError):
        await _VectorStore().add_documents([Document(page_content="x", metadata={})])


def test_vectorstore_as_retriever_is_abstract():
    with pytest.raises(NotImplementedError):
        _VectorStore().as_retriever(5)


async def test_vectorstore_document_exists_is_abstract():
    with pytest.raises(NotImplementedError):
        await _VectorStore().document_exists("d-1")


async def test_vectorstore_delete_documents_is_abstract():
    with pytest.raises(NotImplementedError):
        await _VectorStore().delete_documents("d-1")


async def test_vectorstore_health_check_is_abstract():
    with pytest.raises(NotImplementedError):
        await _VectorStore().health_check()
