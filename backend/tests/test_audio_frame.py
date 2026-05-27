from __future__ import annotations

import struct

import pytest

from app.audio_frame import AudioFrameError, parse_frame


def _build_frame(source: int, seq: int, samples: list[int]) -> bytes:
    buf = bytearray(9 + len(samples) * 2)
    buf[0] = source
    struct.pack_into(">I", buf, 1, seq)
    struct.pack_into(">I", buf, 5, len(samples))
    for i, s in enumerate(samples):
        struct.pack_into("<h", buf, 9 + i * 2, s)
    return bytes(buf)


def test_parse_frame_consultant() -> None:
    frame = _build_frame(0, 1, [100, -100, 0])
    source, pcm = parse_frame(frame)
    assert source == "consultant"
    assert len(pcm) == 6


def test_parse_frame_client() -> None:
    frame = _build_frame(1, 42, [0, 0])
    source, pcm = parse_frame(frame)
    assert source == "client"
    assert pcm == struct.pack("<hh", 0, 0)


def test_parse_frame_too_short() -> None:
    with pytest.raises(AudioFrameError):
        parse_frame(b"\x00\x01")
