from __future__ import annotations

from dataclasses import dataclass


@dataclass(slots=True)
class TranscriptSegment:
    speaker: str
    text: str
    start_seconds: float
    end_seconds: float


async def transcribe(audio_bytes: bytes) -> list[TranscriptSegment]:
    """Placeholder transcription implementation."""
    size_hint = len(audio_bytes)
    return [
        TranscriptSegment(
            speaker="speaker_1",
            text=f"Placeholder transcript for {size_hint} bytes.",
            start_seconds=0.0,
            end_seconds=5.0,
        )
    ]

