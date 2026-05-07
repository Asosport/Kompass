# Tech Stack — Open Decisions

This document tracks the three tech-stack choices that are **deliberately unlocked** for the Kompass pre-implementation phase. Each section lists pros, cons, switching cost, the current default for prototyping, and the trigger that should force a decision.

The goal is not to decide upfront — it is to make the trade-off explicit so we can revisit each one with evidence rather than assumption.

| Decision | Status | Current default (prototyping) | Decision trigger |
|---|---|---|---|
| Transcription | Undecided | Whisper API | Whether the Clarification Agent demo runs *during* or *after* a meeting |
| Orchestration | Undecided | Custom + Pydantic | When the second non-linear agent path appears |
| Cheap LLM | Undecided | Claude Haiku | First cost report after week 2 |

---

## 1. Transcription — Whisper vs Azure Speech

### Whisper (OpenAI API or local `whisper`)

**Pros**
- Trivially fast to ship: one API call, ~30 minutes from zero to working transcript.
- Excellent accuracy on clean audio, broad language support out of the box.
- Local mode (`openai/whisper` or `faster-whisper`) keeps audio off third-party servers — useful if Sogeti raises data-residency concerns.
- Single-vendor billing (OpenAI key already needed for GPT-4o-mini if we go that route).

**Cons**
- Batch-only via the public API. Streaming is not officially supported — we'd have to chunk audio ourselves with audible quality and latency penalties.
- Live partial transcripts (the thing that makes the Clarification Agent feel real-time) are awkward to fake on top of Whisper.
- No native Teams/Outlook hooks.

### Azure Speech (Cognitive Services Speech SDK)

**Pros**
- First-class real-time streaming with partial results, speaker diarization, and word-level timestamps.
- Native fit with Sogeti / Capgemini's Microsoft estate — easier internal sell, possibly already covered by enterprise agreements.
- Cleaner story for future Teams meeting integration.

**Cons**
- SDK setup eats most of a day (regions, keys, endpoints, SDK install on Windows).
- Locks us to Azure for a feature that may end up batch anyway.
- Slightly worse out-of-the-box accuracy than Whisper-large on non-English audio in informal benchmarks.

### Switching cost

Low if we hide transcription behind a single `transcription.py` interface from day one (`transcribe(audio_bytes) -> Transcript`, plus an optional `transcribe_stream(...)`). Swapping providers should then be a single-file change.

### Decision trigger

Decide **before** building the Clarification Agent's real-time UX. If the demo is recorded-and-replayed (post-meeting), Whisper is fine forever. If we want partial transcripts streaming into the UI mid-meeting, switch to Azure Speech.

---

## 2. Orchestration — LangGraph vs Custom + Pydantic

### LangGraph

**Pros**
- Built-in primitives for conditional graphs, retries, checkpointing, and human-in-the-loop — all things an "AI drafts, human approves" product eventually wants.
- Mature integration with LangChain tools, tracing via LangSmith.
- Visual graph debugging.

**Cons**
- Real learning curve (~2–3 days to internalize state, channels, conditional edges).
- Pulls in the LangChain dependency surface, which is large and historically unstable across minor versions.
- Overkill for a mostly-linear pipeline (Listener → Synthesizer → Clarifier/Communicator/Planner → Matcher/Status).

### Custom orchestrator + Pydantic

**Pros**
- Pydantic models for every agent input/output give us validation, IDE completion, and free JSON schemas for the SSE contract.
- A simple `orchestrator.py` (a few hundred lines of `async def` + `asyncio.gather`) is easy to reason about and easy to debug.
- Zero new framework concepts — anything Python developer can read it.

**Cons**
- We rebuild retries, branching, and human-in-the-loop ourselves if/when we need them.
- No free tracing / observability — would need to add OpenTelemetry or print logging.

### Switching cost

Medium. Pydantic models survive a migration unchanged; the orchestrator file itself does not. Migrating later is a few days of work.

### Decision trigger

Stay on custom + Pydantic until the **second** agent path requires conditional branching, retries with state, or human approval gates that span multiple turns. At that point, evaluate LangGraph against the cost of growing the custom orchestrator.

---

## 3. Cheap LLM — GPT-4o-mini vs Claude Haiku

### GPT-4o-mini

**Pros**
- Cheaper per token than Haiku 3.5 at current pricing.
- Excellent tool-use / structured-output support; mature JSON mode.
- Larger ecosystem of tutorials, prompt libraries, eval tooling.

**Cons**
- Adds a second SDK, second API key, second billing dashboard alongside Anthropic (Sonnet 4.5 is locked in for reasoning).
- Two prompt styles to maintain — Anthropic and OpenAI prompt conventions diverge in subtle ways.

### Claude Haiku (3.5 / latest)

**Pros**
- Single-vendor stack with Sonnet 4.5 — one SDK, one key, one billing page, consistent prompt style across reasoning and cheap tasks.
- Excellent for short summarization, classification, formatting tasks — exactly the cheap-task profile we need.
- Easier to swap a Haiku call up to Sonnet (or down) without rewriting the prompt.

**Cons**
- Marginally more expensive per token than GPT-4o-mini at small volumes.
- Smaller ecosystem of off-the-shelf prompt patterns vs OpenAI.

### Switching cost

Very low if we wrap LLM calls behind a thin `llm.py` (`def cheap(prompt: str, *, schema: type[BaseModel]) -> ...`). Swapping is one function body.

### Decision trigger

Run with Haiku through week 2. If the **first cost report** shows cheap-task spend dominates the bill (>40%), switch to GPT-4o-mini. Otherwise, single-vendor simplicity wins.

---

## How to update this document

When a decision is made, replace the "Undecided" row in the table at the top with the chosen option, move the rationale into a short "Decision: <date>" footnote at the end of the relevant section, and link the commit/PR that locked it in. Do not delete the trade-off content — future-us will want to know why we chose what we chose.
