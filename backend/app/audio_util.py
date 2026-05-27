"""Convert WAV bytes to 16 kHz mono PCM for the live pipeline."""

from __future__ import annotations

import wave
from pathlib import Path

import numpy as np

TARGET_RATE = 16_000


def wav_file_to_pcm16_mono_16k(path: Path) -> bytes:
    with wave.open(str(path), "rb") as w:
        channels = w.getnchannels()
        sample_width = w.getsampwidth()
        sample_rate = w.getframerate()
        raw = w.readframes(w.getnframes())

    if sample_width != 2:
        raise ValueError(f"Expected 16-bit WAV, got {sample_width * 8}-bit")

    samples = np.frombuffer(raw, dtype=np.int16)
    if channels > 1:
        samples = samples.reshape(-1, channels).mean(axis=1).astype(np.int16)

    if sample_rate != TARGET_RATE:
        old_len = len(samples)
        new_len = int(old_len * TARGET_RATE / sample_rate)
        if new_len < 1:
            raise ValueError("WAV too short after resample")
        x_old = np.arange(old_len, dtype=np.float64)
        x_new = np.linspace(0, old_len - 1, new_len)
        samples = np.interp(x_new, x_old, samples.astype(np.float64)).astype(np.int16)

    return samples.tobytes()


def pcm16_to_frames(pcm: bytes, frame_bytes: int = 3200) -> list[bytes]:
    """Split PCM into ~100 ms frames (3200 bytes = 1600 int16 samples)."""
    return [pcm[i : i + frame_bytes] for i in range(0, len(pcm), frame_bytes) if i + frame_bytes <= len(pcm)]
