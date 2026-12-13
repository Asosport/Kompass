"""Local streaming transcription with faster-whisper.

Audio arrives as ~100 ms PCM frames per channel. Instead of cutting blindly
every N seconds (which chopped words in half at every boundary), the
``PauseChunker`` waits for a natural pause:

- once a chunk holds at least ``MIN_SECONDS`` of audio, it is flushed as
  soon as the last ``PAUSE_SECONDS`` are quiet;
- if nobody pauses, it is cut at ``MAX_SECONDS`` at the quietest point of
  the last two seconds, and the remainder carries over to the next chunk.

Chunks that are silence throughout are dropped (Whisper hallucinates
"Thank you." on silence), and Whisper's own VAD filter trims the rest.
Segment timestamps are offsets from the start of that channel's audio,
not from the start of the chunk.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass
from functools import lru_cache

import numpy as np

from app.config import get_settings

logger = logging.getLogger(__name__)

SAMPLE_RATE = 16_000
MIN_SECONDS = 3.0
MAX_SECONDS = 10.0
PAUSE_SECONDS = 0.4
WINDOW_SECONDS = 0.05
SILENCE_RMS = 0.004  # absolute floor, float32 scale
PAUSE_RELATIVE = 0.25  # a window is "quiet" below this fraction of the chunk RMS


@dataclass(slots=True)
class TranscriptSegment:
    speaker: str
    text: str
    start_seconds: float
    end_seconds: float


def _rms(x: np.ndarray) -> float:
    if x.size == 0:
        return 0.0
    return float(np.sqrt(np.mean(np.square(x, dtype=np.float64))))


class PauseChunker:
    """Accumulates float32 audio for one channel and emits pause-aligned chunks."""

    def __init__(self) -> None:
        self._buf = np.zeros(0, dtype=np.float32)
        self.offset_seconds = 0.0  # channel time at the start of ``_buf``

    def push(self, audio: np.ndarray) -> list[tuple[float, np.ndarray]]:
        """Add audio; return ``(start_seconds, chunk)`` pairs ready to transcribe."""
        self._buf = np.concatenate([self._buf, audio])
        out: list[tuple[float, np.ndarray]] = []
        while True:
            cut = self._find_cut()
            if cut is None:
                break
            out.append(self._take(cut))
        return out

    def flush(self) -> list[tuple[float, np.ndarray]]:
        if self._buf.size < int(0.25 * SAMPLE_RATE):
            return []
        return [self._take(self._buf.size)]

    def _take(self, n: int) -> tuple[float, np.ndarray]:
        start = self.offset_seconds
        chunk, self._buf = self._buf[:n], self._buf[n:]
        self.offset_seconds += n / SAMPLE_RATE
        return start, chunk

    def _find_cut(self) -> int | None:
        n = self._buf.size
        min_n = int(MIN_SECONDS * SAMPLE_RATE)
        if n < min_n:
            return None
        threshold = max(SILENCE_RMS, PAUSE_RELATIVE * _rms(self._buf))
        pause_n = int(PAUSE_SECONDS * SAMPLE_RATE)
        if _rms(self._buf[-pause_n:]) < threshold:
            return n
        max_n = int(MAX_SECONDS * SAMPLE_RATE)
        if n < max_n:
            return None
        # No pause: cut at the quietest window in the last two seconds.
        win = int(WINDOW_SECONDS * SAMPLE_RATE)
        search_start = max_n - 2 * SAMPLE_RATE
        best, best_rms = max_n, float("inf")
        for i in range(search_start, max_n - win + 1, win):
            r = _rms(self._buf[i : i + win])
            if r < best_rms:
                best, best_rms = i + win // 2, r
        return best


def is_silence(chunk: np.ndarray) -> bool:
    return _rms(chunk) < SILENCE_RMS


@lru_cache(maxsize=1)
def _model():  # type: ignore[no-untyped-def]
    from faster_whisper import WhisperModel

    s = get_settings()
    return WhisperModel(s.whisper_model, device=s.whisper_device, compute_type=s.whisper_compute_type)


def preload_model() -> None:
    """Warm the Whisper model (called in the background at startup)."""
    _model()


def pcm16_to_float(pcm_bytes: bytes) -> np.ndarray:
    return np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32) / 32768.0


def _run_whisper(audio: np.ndarray) -> list[tuple[str, float, float]]:
    segments, _ = _model().transcribe(
        audio,
        beam_size=5,
        vad_filter=True,
        condition_on_previous_text=False,
        # Biases decoding toward project terms ("Kompass", not "Compass").
        hotwords=get_settings().whisper_vocabulary or None,
    )
    return [(seg.text.strip(), seg.start, seg.end) for seg in segments]


async def stream_transcribe(
    chunks: AsyncIterator[tuple[str, bytes]],
) -> AsyncIterator[TranscriptSegment]:
    """Consume ``(channel, pcm16_bytes)`` frames and yield transcript segments."""
    chunkers: dict[str, PauseChunker] = {}

    async def transcribe(source: str, start: float, audio: np.ndarray) -> list[TranscriptSegment]:
        if is_silence(audio):
            return []
        results = await asyncio.to_thread(_run_whisper, audio)
        logger.debug("Whisper: %.1fs of %s -> %d segment(s)", audio.size / SAMPLE_RATE, source, len(results))
        return [
            TranscriptSegment(speaker=source, text=text, start_seconds=start + s, end_seconds=start + e)
            for text, s, e in results
            if text
        ]

    async for source, pcm in chunks:
        chunker = chunkers.setdefault(source, PauseChunker())
        for start, audio in chunker.push(pcm16_to_float(pcm)):
            for seg in await transcribe(source, start, audio):
                yield seg

    for source, chunker in chunkers.items():
        for start, audio in chunker.flush():
            for seg in await transcribe(source, start, audio):
                yield seg
