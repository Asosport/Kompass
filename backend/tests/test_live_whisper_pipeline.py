"""Live PCM → Whisper pipeline (no browser)."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from app.audio_util import pcm16_to_frames, wav_file_to_pcm16_mono_16k
from app.meeting_hub import get_hub

DEMO_WAV = Path(__file__).resolve().parent.parent / "data" / "sample_audio" / "demo_speech.wav"


def test_demo_wav_produces_transcript_events() -> None:
    asyncio.run(_run_demo_pipeline_test())


async def _run_demo_pipeline_test() -> None:
    if not DEMO_WAV.is_file():
        pytest.skip("demo_speech.wav missing — see scripts/make_demo_wav.ps1")

    try:
        from app.transcription import preload_model

        preload_model()
    except Exception as exc:
        pytest.skip(f"Whisper model unavailable: {exc}")

    meeting_id = "test-whisper-pipeline"
    hub = get_hub(meeting_id)
    queue = hub.attach_subscriber()
    hub.start()

    pcm = wav_file_to_pcm16_mono_16k(DEMO_WAV)
    for chunk in pcm16_to_frames(pcm):
        await hub.push_pcm("consultant", chunk)
    await hub.end_audio()

    events: list[str] = []
    transcripts: list[str] = []
    while True:
        try:
            event = await asyncio.wait_for(queue.get(), timeout=120.0)
        except TimeoutError:
            break
        if event is None:
            break
        events.append(event.event)
        if event.event == "transcript" and event.data:
            transcripts.append(str(event.data.get("text", "")))

    hub.detach_subscriber(queue)

    assert "transcript" in events, f"got events: {set(events)}"
    assert any(len(t) > 3 for t in transcripts), f"transcripts: {transcripts}"


# silence pytest collecting the helper as a test
_run_demo_pipeline_test.__test__ = False  # type: ignore[attr-defined]
