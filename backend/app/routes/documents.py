from __future__ import annotations

from fastapi import APIRouter, File, UploadFile

from app.agents import listener
from app.meeting_hub import get_hub

router = APIRouter(prefix="/api/meetings", tags=["documents"])


@router.post("/{meeting_id}/documents")
async def upload_document(
    meeting_id: str,
    file: UploadFile = File(...),
) -> dict:
    content = await file.read()
    filename = file.filename or "upload.bin"
    text = await listener.ingest_document(content, filename, meeting_id=meeting_id)
    hub = get_hub(meeting_id)
    hub.set_document_context(text)
    return {
        "meeting_id": meeting_id,
        "filename": filename,
        "chars_ingested": len(text),
    }
