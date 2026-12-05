# utils/uploads.py
#
# Validation partagée des uploads, appliquée à l'identique sur tous les points d'entrée
# qui alimentent le pipeline RAG (POST /tenders/{id}/files et POST /ingest).

from fastapi import HTTPException, UploadFile, status

# Formats réellement supportés par le parser Docling (providers/parsers/docling_parser.py).
# Chaque extension est liée à son (ses) Content-Type légitime(s) : on rejette aussi les
# incohérences extension/Content-Type, pas seulement les formats hors liste.
EXTENSION_CONTENT_TYPES: dict[str, set[str]] = {
    ".pdf": {"application/pdf"},
    ".docx": {"application/vnd.openxmlformats-officedocument.wordprocessingml.document"},
}
SUPPORTED_FORMATS_STR = "PDF (.pdf), Word (.docx)"

_READ_CHUNK_SIZE = 1024 * 1024  # 1 Mo


def _extension(filename: str) -> str:
    return ("." + filename.rsplit(".", 1)[-1].lower()) if "." in filename else ""


async def read_validated_upload(file: UploadFile, max_size_mb: int) -> bytes:
    """
    Valide le type puis lit le contenu d'un upload, sans jamais charger en mémoire un
    fichier qui dépasse la limite.

    Règles (identiques sur tous les points d'entrée) :
      - l'extension ET le Content-Type doivent correspondre à un format supporté par
        Docling, et être cohérents entre eux ;
      - la taille est rejetée AVANT toute lecture si `file.size` est connu (Starlette le
        renseigne depuis le part multipart), sinon la lecture est interrompue dès que le
        cumul dépasse la limite.

    Args:
        file: Upload FastAPI/Starlette.
        max_size_mb: Taille maximale autorisée, en mégaoctets.

    Raises:
        HTTPException 422: type/Content-Type non supporté ou incohérent, ou fichier trop volumineux.

    Returns:
        Le contenu binaire validé du fichier.
    """
    filename = file.filename or ""
    extension = _extension(filename)
    content_type = (file.content_type or "").split(";")[0].strip().lower()

    allowed_content_types = EXTENSION_CONTENT_TYPES.get(extension)
    if allowed_content_types is None or content_type not in allowed_content_types:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            f"Type de fichier non supporté. Formats acceptés : {SUPPORTED_FORMATS_STR}.",
        )

    max_bytes = max_size_mb * 1024 * 1024

    # Rejet immédiat si la taille est annoncée, avant de lire le moindre octet.
    if file.size is not None and file.size > max_bytes:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            f"Fichier trop volumineux (max {max_size_mb} Mo).",
        )

    # Lecture bornée : on s'arrête dès le dépassement, sans bufferiser un gros fichier en entier.
    buffer = bytearray()
    while True:
        chunk = await file.read(_READ_CHUNK_SIZE)
        if not chunk:
            break
        if len(buffer) + len(chunk) > max_bytes:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                f"Fichier trop volumineux (max {max_size_mb} Mo).",
            )
        buffer.extend(chunk)

    return bytes(buffer)
