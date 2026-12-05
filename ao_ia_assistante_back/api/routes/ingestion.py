# api/routes/ingestion.py

import logging
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, UploadFile, status

from api.dependencies import get_rag_pipeline
from core.config import get_settings
from models.schemas import IngestResponse
from pipeline.rag_pipeline import RagPipeline
from utils.tempfiles import write_temp_file
from utils.uploads import read_validated_upload

logger = logging.getLogger(__name__)
settings = get_settings()

router = APIRouter(tags=["RAG - Ingestion"])
RagDep = Annotated[RagPipeline, Depends(get_rag_pipeline)]


@router.post("/ingest", status_code=status.HTTP_201_CREATED)
async def ingest_document(rag_pipeline: RagDep, file: UploadFile) -> IngestResponse:
    """Indexe un PDF/DOCX isolé dans Qdrant (extraction, chunking, embedding).

    Endpoint de DEBUG uniquement, exposé seulement si ENVIRONMENT=development (voir
    api/router.py). Il n'est rattaché à aucun appel d'offre : pas de ligne Postgres ni
    d'objet MinIO, et le payload Qdrant ne porte ni tender_id, ni document_id, ni title.
    Le flux nominal est `POST /api/tenders/{tender_id}/files`, qui orchestre Postgres +
    MinIO + Qdrant et renseigne ces métadonnées à partir de l'AO associé.
    """
    contents = await read_validated_upload(file, settings.MAX_UPLOAD_SIZE_MB)

    suffix = Path(file.filename or "").suffix
    tmp_path = await write_temp_file(contents, suffix)

    try:
        chunks_indexed = await rag_pipeline.ingest_document(str(tmp_path), file.filename or tmp_path.name)
    except FileExistsError as exc:
        logger.warning("Ingestion refusée (document déjà indexé) : %s", file.filename)
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except ValueError as exc:
        logger.warning("Ingestion refusée (format invalide) : %s", file.filename)
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    except RuntimeError as exc:
        logger.warning("Échec du traitement du document '%s' : %s", file.filename, exc)
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
    except Exception as exc:
        logger.exception("Échec inattendu de l'ingestion de '%s'", file.filename)
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, "Échec de l'ingestion du document.") from exc
    finally:
        tmp_path.unlink(missing_ok=True)

    return IngestResponse(filename=file.filename or tmp_path.name, chunks_indexed=chunks_indexed)