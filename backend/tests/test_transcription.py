from __future__ import annotations

import numpy as np

from app.transcription import MAX_SECONDS, SAMPLE_RATE, PauseChunker, is_silence

rng = np.random.default_rng(0)


def speech(seconds: float) -> np.ndarray:
    return (0.2 * rng.standard_normal(int(seconds * SAMPLE_RATE))).astype(np.float32)


def silence(seconds: float) -> np.ndarray:
    return (0.0005 * rng.standard_normal(int(seconds * SAMPLE_RATE))).astype(np.float32)


def feed(chunker: PauseChunker, audio: np.ndarray) -> list[tuple[float, np.ndarray]]:
    out = []
    frame = SAMPLE_RATE // 10
    for i in range(0, audio.size, frame):
        out += chunker.push(audio[i : i + frame])
    return out


def test_waits_for_a_pause_before_cutting() -> None:
    c = PauseChunker()
    assert feed(c, speech(4.0)) == []  # past MIN_SECONDS but nobody paused
    chunks = feed(c, silence(0.5))
    assert len(chunks) == 1
    start, audio = chunks[0]
    assert start == 0.0
    assert 4.3 <= audio.size / SAMPLE_RATE <= 4.6


def test_forces_a_cut_without_pauses_and_tracks_offsets() -> None:
    c = PauseChunker()
    audio = speech(MAX_SECONDS + 3)
    quiet_at = int((MAX_SECONDS - 1) * SAMPLE_RATE)
    audio[quiet_at : quiet_at + 1600] *= 0.01  # a breath one second before the hard limit
    chunks = feed(c, audio)
    assert len(chunks) == 1
    cut_seconds = chunks[0][1].size / SAMPLE_RATE
    assert MAX_SECONDS - 1.05 <= cut_seconds <= MAX_SECONDS - 0.85
    rest = c.flush()
    assert rest and abs(rest[0][0] - cut_seconds) < 1e-9


def test_silence_detection() -> None:
    assert is_silence(silence(1.0))
    assert not is_silence(speech(1.0))
