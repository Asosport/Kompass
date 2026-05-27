from __future__ import annotations

import struct

HEADER_SIZE = 9
SOURCE_LABELS = {0: "consultant", 1: "client"}


class AudioFrameError(ValueError):
    pass


def parse_frame(frame: bytes) -> tuple[str, bytes]:
    """Parse a framed audio message from the frontend WebSocket client.

    Wire format (see frontend/src/lib/wsClient.ts):
      uint8 sourceLabel | uint32 seq (BE) | uint32 sampleCount (BE) | int16[N] pcm (LE)
    """
    if len(frame) < HEADER_SIZE:
        raise AudioFrameError(f"Frame too short: {len(frame)} bytes")

    source_label = frame[0]
    sample_count = struct.unpack_from(">I", frame, 5)[0]
    expected_len = HEADER_SIZE + sample_count * 2

    if len(frame) < expected_len:
        raise AudioFrameError(
            f"Frame truncated: expected {expected_len} bytes, got {len(frame)}"
        )

    source = SOURCE_LABELS.get(source_label)
    if source is None:
        raise AudioFrameError(f"Unknown source label: {source_label}")

    pcm = frame[HEADER_SIZE:expected_len]
    return source, pcm
