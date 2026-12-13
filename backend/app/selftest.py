"""Check that the configured Anthropic key and models actually work.

    python -m app.selftest                       # from backend/
    docker compose exec kompass python -m app.selftest

Makes one tiny structured call per model tier (a fraction of a cent) and
prints a readable verdict. Exit code 0 means both tiers answered.
"""

from __future__ import annotations

import asyncio
import sys
import time

from pydantic import BaseModel

from app import llm
from app.config import get_settings


class _Ping(BaseModel):
    ok: bool


async def run() -> int:
    settings = get_settings()
    if not settings.anthropic_api_key:
        print("ANTHROPIC_API_KEY is not set. Kompass will run, but every result is placeholder text.")
        return 2

    tiers = (
        ("reasoning", settings.reasoning_model, llm.reason),
        ("cheap", settings.cheap_model, llm.cheap),
    )
    failed = 0
    for tier, model, call in tiers:
        start = time.monotonic()
        try:
            result = await call(
                system="You are a connectivity check. Set ok to true.",
                user="ping",
                schema=_Ping,
                max_tokens=2000,
                effort="low",
            )
        except llm.LLMError as exc:
            failed += 1
            print(f"FAIL  {tier:<9} {model}: {exc}")
            continue
        verdict = "OK  " if result.ok else "ODD "
        print(f"{verdict}  {tier:<9} {model}: answered in {time.monotonic() - start:.1f}s")
    if failed:
        print("\nKompass falls back to placeholder text for every step that uses a failing tier.")
    return 1 if failed else 0


def main() -> None:
    sys.exit(asyncio.run(run()))


if __name__ == "__main__":
    main()
