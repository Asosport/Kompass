from __future__ import annotations

import io
from collections.abc import AsyncIterator

from app.models import ListenerContext, SegmentRecord
from app.transcription import TranscriptSegment


async def run(transcript_text: str) -> dict:
    """Backward-compatible one-shot interface used by the orchestrator."""
    word_count = len(transcript_text.split())
    return {
        "word_count": word_count,
        "full_text": transcript_text,
        "transcript_preview": transcript_text[:220],
        "speakers": [],
        "document_context": None,
    }


async def run_streaming(
    segments: AsyncIterator[TranscriptSegment],
    initial_context: ListenerContext | None = None,
) -> AsyncIterator[ListenerContext]:
    """Consume TranscriptSegments and emit an updated ListenerContext after each one."""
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
        yield ctx


async def ingest_document(content: bytes, filename: str) -> str:
    """One-shot document ingestion via unstructured. Returns plain text."""
    from unstructured.partition.auto import partition  # noqa: PLC0415

    elements = partition(file=io.BytesIO(content), metadata_filename=filename)
    return "\n\n".join(str(el) for el in elements if str(el).strip())
