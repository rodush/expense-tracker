from __future__ import annotations

import logging
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, UploadFile
from fastapi.responses import StreamingResponse

from app.dependencies import get_dataset_service, get_upload_service
from app.routers.responses import csv_attachment
from app.services.dataset_service import DatasetService
from app.services.upload_service import MAX_UPLOAD_SIZE_BYTES, UploadService

router = APIRouter()
logger = logging.getLogger("expense_tracker")


@router.post("/upload")
async def upload_expense_file(
    file: Annotated[UploadFile, File(...)],
    service: Annotated[UploadService, Depends(get_upload_service)],
) -> dict[str, Any]:
    logger.info("Upload requested")
    return await service.process_upload(
        file.filename, await file.read(MAX_UPLOAD_SIZE_BYTES + 1)
    )


@router.get("/download/{download_id}")
def download_categorized_file(
    download_id: str,
    service: Annotated[DatasetService, Depends(get_dataset_service)],
) -> StreamingResponse:
    logger.info(
        "download.started",
        extra={"operation": "download", "download_id": download_id},
    )
    return csv_attachment(
        service.download_csv(download_id), f"categorized_{download_id}.csv"
    )
