from __future__ import annotations


async def run(transcript_text: str) -> dict:
    """Extract lightweight context from transcript text."""
    word_count = len(transcript_text.split())
    return {
        "word_count": word_count,
        "summary": "Transcript received and parsed by Listener Agent.",
        "transcript_preview": transcript_text[:220],
    }

