# tests/test_uploads.py
#
# Couvre read_validated_upload (validation partagée des uploads, I6/I7). Priorité aux CAS
# D'ERREUR (toutes les gardes 422), que le chemin heureux de file_service/ingestion n'exerce
# pas : type non supporté, incohérence extension/Content-Type, taille annoncée trop grande,
# et dépassement détecté en cours de lecture (taille non annoncée).

import io

import pytest
from fastapi import HTTPException
from starlette.datastructures import Headers, UploadFile

from utils.uploads import read_validated_upload

pytestmark = pytest.mark.asyncio


def _upload(data: bytes, *, filename: str, content_type: str, size=None) -> UploadFile:
    return UploadFile(
        file=io.BytesIO(data),
        size=size,
        filename=filename,
        headers=Headers({"content-type": content_type}),
    )


async def test_rejects_unsupported_extension():
    upload = _upload(b"texte", filename="note.txt", content_type="text/plain")
    with pytest.raises(HTTPException) as exc:
        await read_validated_upload(upload, max_size_mb=50)
    assert exc.value.status_code == 422


async def test_rejects_extension_content_type_mismatch():
    # Extension supportée (.pdf) mais Content-Type incohérent -> rejeté.
    upload = _upload(b"%PDF", filename="doc.pdf", content_type="text/plain")
    with pytest.raises(HTTPException) as exc:
        await read_validated_upload(upload, max_size_mb=50)
    assert exc.value.status_code == 422


async def test_rejects_when_declared_size_exceeds_max():
    # file.size annoncé (Starlette) : rejet AVANT toute lecture.
    upload = _upload(
        b"%PDF petit corps",
        filename="doc.pdf",
        content_type="application/pdf",
        size=2 * 1024 * 1024,  # 2 Mo annoncés
    )
    with pytest.raises(HTTPException) as exc:
        await read_validated_upload(upload, max_size_mb=1)
    assert exc.value.status_code == 422


async def test_rejects_when_streamed_size_exceeds_max():
    # Taille non annoncée (size=None) : le dépassement est détecté pendant la lecture bornée.
    big = b"x" * (1024 * 1024 + 1)  # > 1 Mo
    upload = _upload(big, filename="doc.pdf", content_type="application/pdf", size=None)
    with pytest.raises(HTTPException) as exc:
        await read_validated_upload(upload, max_size_mb=1)
    assert exc.value.status_code == 422


async def test_accepts_valid_pdf_and_returns_content():
    upload = _upload(b"%PDF-1.4 ok", filename="doc.pdf", content_type="application/pdf")
    contents = await read_validated_upload(upload, max_size_mb=50)
    assert contents == b"%PDF-1.4 ok"


async def test_accepts_content_type_with_charset_parameter():
    # Le paramètre ;charset ne doit pas faire échouer la validation (split sur ';').
    upload = _upload(
        b"%PDF-1.4 ok",
        filename="doc.pdf",
        content_type="application/pdf; charset=utf-8",
    )
    contents = await read_validated_upload(upload, max_size_mb=50)
    assert contents == b"%PDF-1.4 ok"
