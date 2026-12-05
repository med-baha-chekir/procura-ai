# api/routes/tenders.py

from fastapi import APIRouter, Depends, status, UploadFile, File
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Annotated

from api.dependencies import get_rag_pipeline, get_rag_pipeline_optional
from core.database import get_db
from models.schemas import TenderCreate, TenderUpdate, TenderResponse, TenderFileResponse
from pipeline.rag_pipeline import RagPipeline
from services.tender_service import TenderService
from services.file_service import FileService


router = APIRouter(prefix="/tenders", tags=["Tenders"])

DBDep = Annotated[AsyncSession, Depends(get_db)]
FileDep = Annotated[UploadFile, File()]
RagDep = Annotated[RagPipeline, Depends(get_rag_pipeline)]
OptionalRagDep = Annotated[RagPipeline | None, Depends(get_rag_pipeline_optional)]


@router.post("/", response_model=TenderResponse, status_code=status.HTTP_201_CREATED)
async def create_tender(payload: TenderCreate, db: DBDep):
    return await TenderService(db).create(payload)


@router.get("/", response_model=list[TenderResponse])
async def list_tenders(db: DBDep):
    return await TenderService(db).list_all()


@router.get("/{tender_id}", response_model=TenderResponse)
async def get_tender(tender_id: str, db: DBDep):
    return await TenderService(db).get_by_id(tender_id)


@router.patch("/{tender_id}", response_model=TenderResponse)
async def update_tender(tender_id: str, payload: TenderUpdate, db: DBDep):
    return await TenderService(db).update(tender_id, payload)


@router.delete("/{tender_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_tender(tender_id: str, db: DBDep, rag_pipeline: OptionalRagDep):
    await TenderService(db, rag_pipeline).delete(tender_id)


@router.post(
    "/{tender_id}/files",
    response_model=TenderFileResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_file(tender_id: str, db: DBDep, file: FileDep, rag_pipeline: RagDep):
    return await FileService(db, rag_pipeline).upload(tender_id, file)


@router.delete(
    "/{tender_id}/files/{file_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_file(tender_id: str, file_id: str, db: DBDep, rag_pipeline: OptionalRagDep):
    await FileService(db, rag_pipeline).delete(tender_id, file_id)


@router.get("/{tender_id}/files/{file_id}/download-url")
async def get_file_download_url(tender_id: str, file_id: str, db: DBDep):
    url = await FileService(db).get_download_url(tender_id, file_id)
    return {"url": url}