from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass
from functools import lru_cache

import numpy as np

logger = logging.getLogger(__name__)

SAMPLE_RATE = 16_000
# Accumulate this many seconds of PCM before sending a chunk to Whisper.
# Shorter = more responsive, but worse accuracy on sentence boundaries.
_CHUNK_SECONDS = 2
_CHUNK_SAMPLES = SAMPLE_RATE * _CHUNK_SECONDS


@dataclass(slots=True)
class TranscriptSegment:
    speaker: str  # 'consultant' or 'client' — set by the caller / WebSocket source label
    text: str
    start_seconds: float
    end_seconds: float


@lru_cache(maxsize=1)
def _model():  # type: ignore[return]
    from faster_whisper import WhisperModel  # noqa: PLC0415

    return WhisperModel("base", device="cpu", compute_type="int8")


def preload_model() -> None:
    """Warm the Whisper model (call from FastAPI startup)."""
    _model()


def _pcm_to_float(pcm_bytes: bytes) -> np.ndarray:
    return np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32) / 32768.0


def _run_whisper(audio: np.ndarray) -> list[tuple[str, float, float]]:
    segments, _ = _model().transcribe(audio, beam_size=5)
    return [(seg.text.strip(), seg.start, seg.end) for seg in segments]


async def stream_transcribe(
    chunks: AsyncIterator[tuple[str, bytes]],
) -> AsyncIterator[TranscriptSegment]:
    """Consume (source_label, pcm_bytes) pairs and yield TranscriptSegments.

    Accumulates _CHUNK_SECONDS of audio per source before sending to Whisper,
    faking real-time with a sliding window. Swap _run_whisper for Azure Speech
    SDK if true streaming is needed later.
    """
    buffers: dict[str, list[bytes]] = {}

    async def _flush_source(source: str, buf: list[bytes]) -> AsyncIterator[TranscriptSegment]:
        if not buf:
            return
        accumulated = b"".join(buf)
        if len(accumulated) // 2 < SAMPLE_RATE // 4:
            return
        audio = _pcm_to_float(accumulated)
        results = await asyncio.to_thread(_run_whisper, audio)
        for text, start, end in results:
            if text:
                yield TranscriptSegment(
                    speaker=source, text=text, start_seconds=start, end_seconds=end
                )

    async for source, pcm_bytes in chunks:
        buf = buffers.setdefault(source, [])
        buf.append(pcm_bytes)

        accumulated = b"".join(buf)
        if len(accumulated) // 2 < _CHUNK_SAMPLES:
            continue

        audio = _pcm_to_float(accumulated)
        buffers[source] = []

        logger.info("Whisper transcribing %.1fs for source=%s", len(audio) / SAMPLE_RATE, source)
        results = await asyncio.to_thread(_run_whisper, audio)
        logger.info("Whisper returned %d segment(s) for source=%s", len(results), source)
        for text, start, end in results:
            if text:
                yield TranscriptSegment(speaker=source, text=text, start_seconds=start, end_seconds=end)

    for source, buf in list(buffers.items()):
        async for seg in _flush_source(source, buf):
            yield seg


async def transcribe(audio_bytes: bytes, source: str = "speaker_1") -> list[TranscriptSegment]:
    """One-shot transcription for a complete audio buffer (used by the WebSocket endpoint)."""
    audio = _pcm_to_float(audio_bytes)
    results = await asyncio.to_thread(_run_whisper, audio)
    return [
        TranscriptSegment(speaker=source, text=text, start_seconds=start, end_seconds=end)
        for text, start, end in results
        if text
    ]
