from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, File, HTTPException, UploadFile

from app import documents, meeting_hub
from app.routes.ids import check_meeting_id

router = APIRouter(prefix="/api/meetings", tags=["documents"])


@router.post("/{meeting_id}/documents")
async def upload_document(meeting_id: str, file: Annotated[UploadFile, File()]) -> dict:
    check_meeting_id(meeting_id)
    content = await file.read(documents.MAX_UPLOAD_BYTES + 1)
    if len(content) > documents.MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="File is larger than 20 MB.")
    filename = file.filename or "upload.txt"
    try:
        text = await documents.ingest_document(content, filename, meeting_id)
    except documents.UnsupportedDocumentError as exc:
        raise HTTPException(status_code=415, detail=str(exc)) from exc
    except Exception as exc:  # malformed PDF/DOCX
        raise HTTPException(status_code=422, detail=f"Could not read '{filename}'.") from exc
    if not text:
        raise HTTPException(status_code=422, detail=f"No text found in '{filename}'.")
    meeting_hub.set_document(meeting_id, text)
    hub = meeting_hub.existing_hub(meeting_id)
    if hub is not None and not hub.finished:
        hub.document_context = meeting_hub.get_document(meeting_id)
    return {"meeting_id": meeting_id, "filename": filename, "chars_ingested": len(text)}
