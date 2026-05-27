from __future__ import annotations

import io
import uuid
from collections.abc import AsyncIterator

from app.embeddings import embed_text_async as _embed
from app.models import ListenerContext, SegmentRecord
from app.transcription import TranscriptSegment
from app.vectorstore import get_vector_store


async def _related_document_context(meeting_id: str, query_text: str) -> str | None:
    vector = await _embed(query_text[:2000])
    store = await get_vector_store()
    hits = await store.search(query_vector=vector, limit=3)
    chunks = [
        hit["payload"].get("text", "")
        for hit in hits
        if hit.get("payload", {}).get("meeting_id") == meeting_id
    ]
    chunks = [c for c in chunks if c]
    if not chunks:
        return None
    return "\n\n---\n\n".join(chunks)


async def _upsert_segment(meeting_id: str, speaker: str, text: str) -> None:
    vector = await _embed(text)
    store = await get_vector_store()
    item_id = f"{meeting_id}:{uuid.uuid4().hex}"
    await store.upsert(
        item_id=item_id,
        payload={"meeting_id": meeting_id, "speaker": speaker, "text": text},
        vector=vector,
    )


async def run(transcript_text: str, meeting_id: str = "default") -> dict:
    word_count = len(transcript_text.split())
    doc_context = await _related_document_context(meeting_id, transcript_text)
    return {
        "word_count": word_count,
        "full_text": transcript_text,
        "transcript_preview": transcript_text[:220],
        "speakers": [],
        "document_context": doc_context,
    }


async def run_streaming(
    segments: AsyncIterator[TranscriptSegment],
    initial_context: ListenerContext | None = None,
    meeting_id: str = "default",
) -> AsyncIterator[ListenerContext]:
    ctx = initial_context or ListenerContext()

    async for seg in segments:
        ctx.segments.append(
            SegmentRecord(speaker=seg.speaker, text=seg.text, start=seg.start_seconds, end=seg.end_seconds)
        )
        ctx.full_text += f"\n[{seg.speaker}] {seg.text}"
        ctx.word_count = len(ctx.full_text.split())
        ctx.token_estimate = ctx.word_count * 4 // 3
        if seg.speaker not in ctx.speakers:
            ctx.speakers.append(seg.speaker)
        await _upsert_segment(meeting_id, seg.speaker, seg.text)
        yield ctx


async def ingest_document(
    content: bytes,
    filename: str,
    meeting_id: str = "default",
) -> str:
    from unstructured.partition.auto import partition  # noqa: PLC0415

    elements = partition(file=io.BytesIO(content), metadata_filename=filename)
    text = "\n\n".join(str(el) for el in elements if str(el).strip())
    if not text.strip():
        return ""

    store = await get_vector_store()
    chunk_size = 500
    for i in range(0, len(text), chunk_size):
        chunk = text[i : i + chunk_size]
        vector = await _embed(chunk)
        await store.upsert(
            item_id=f"{meeting_id}:doc:{filename}:{i}",
            payload={"meeting_id": meeting_id, "speaker": "document", "text": chunk, "filename": filename},
            vector=vector,
        )
    return text
