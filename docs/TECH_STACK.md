# Tech Stack — Open Decisions

> **Status, December 2026.** This file is the original decision log and is kept for history. What the code does today: local faster-whisper with pause-aligned chunks (not the Whisper API), browser audio over a framed WebSocket, Claude Sonnet 5.5 / Haiku 5.5 through structured outputs, local hash embeddings, pypdf + python-docx for documents. See the README for the current stack.


This document tracks the three tech-stack choices that are **deliberately unlocked** for the Kompass pre-implementation phase. Each section lists pros, cons, switching cost, the current default for prototyping, and the trigger that should force a decision.

The goal is not to decide upfront — it is to make the trade-off explicit so we can revisit each one with evidence rather than assumption.

| Decision | Status | Current default (prototyping) | Decision trigger |
|---|---|---|---|
| Transcription | **Trigger fired 2026-05-08, choice pending** — see [section 1](#1-transcription--whisper-vs-azure-speech) | Whisper API | Whether the Clarification Agent demo runs *during* or *after* a meeting |
| Orchestration | Undecided | Custom + Pydantic | When the second non-linear agent path appears |
| Cheap LLM | Undecided | Claude Haiku | First cost report after week 2 |
| Audio capture path | **Decided 2026-05-08: A2 (browser `getUserMedia` + `getDisplayMedia`)** — see [section 4](#4-audio-capture-path-browser-getusermedia--getdisplaymedia) | n/a | n/a (decision made up front to enable real-time UX) |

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

> **2026-05-08 — trigger fired.** With audio capture set to A2 (see [section 4](#4-audio-capture-path-browser-getusermedia--getdisplaymedia)), the Clarification Agent runs *during* the meeting on a rolling window, so the streaming branch of the trigger applies. We still have two viable answers: chunked `faster-whisper` running locally on the consultant's laptop (cheap, fully on-device, fakes streaming with 5–10 s sliding chunks) vs Azure Speech (true streaming, paid, audio leaves the laptop). Choice owner: @melvin to align with @lawer before either touches `backend/app/transcription.py`. Tracked as a Week 19 backlog task.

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

## 4. Audio capture path — browser `getUserMedia` + `getDisplayMedia`

Kompass is a local-only product (no Teams bot, no Outlook plugin, see [PROJECT_BRIEF.md](PROJECT_BRIEF.md)). The hero feature — real-time clarification — needs live audio anyway. The question is *how* the consultant's laptop hears the meeting.

Three options were on the table:

### A1 — Browser microphone only

Frontend grabs only `navigator.mediaDevices.getUserMedia({ audio: true })` and streams it to FastAPI over WebSocket. Cheapest to build (~2–3 days) and stays on the existing Vite + FastAPI stack. The deal-breaker: the laptop mic only picks up the client's voice through the speakers, which is muddy and degrades clarification quality.

### A2 — Browser mic + system audio via `getDisplayMedia` *(chosen)*

Frontend grabs both:
- `navigator.mediaDevices.getUserMedia({ audio: true })` for the consultant's voice (labelled `consultant`).
- `navigator.mediaDevices.getDisplayMedia({ audio: true, video: true })` with the user picking the Teams window — labelled `client`. (Chrome requires `video: true` even when only audio is wanted.)

Both streams are downsampled to 16 kHz mono PCM in an `AudioWorklet` and posted to `/ws/audio/{meeting_id}` as labelled chunks. The backend trusts the `source` label, so we get free per-speaker attribution without running a diarization model.

**Why we picked this**

- Keeps the "responsive / live clarification" UX the validation interviews asked for.
- No bot in the meeting. The client never sees an extra participant — addresses the trust problem with new customers.
- No Microsoft Graph / Teams app registration, no IT approval cycle.
- Same stack as today: FastAPI + Vite + SSE, plus one new WebSocket endpoint. No native code.
- Privacy story is clean: with `faster-whisper` running locally, audio never leaves the consultant's laptop except for LLM calls on the extracted text.

**Constraints we accept**

- Browser support: Chrome / Edge on Windows and macOS. Firefox and Safari are out. Sogeti consultants are on Edge, so this is fine. **Document it as a hard requirement in the README.**
- The consultant clicks "share Teams window with audio" once at meeting start. We treat this as the consent moment and pair it with a UI banner ("Kompass is listening — please disclose to your client").
- If the browser tab is backgrounded, the `AudioWorklet` throttles. Demo guidance: keep the tab visible. v1 (Tauri) fixes this.

### A3 — Tauri / Electron desktop app with native loopback

True OS-level system audio capture (WASAPI loopback on Windows, CoreAudio on macOS), distributable as `.exe` / `.app`. This is what the post-internship v1 should be. Roughly a week of native code plus packaging pain — out of scope for the 4-week build. **Parked, not killed.**

### Switching cost

Low for A1 ↔ A2 (one extra `getDisplayMedia` call in the frontend, no backend change). High for A2 → A3 (new desktop shell, native audio module, code-signing, installer). The WebSocket protocol between frontend and backend is identical across A1/A2/A3, so all the backend work done now carries forward to a Tauri shell later.

### Decision

**A2, chosen 2026-05-08.** The streaming-transcription decision (section 1) is now downstream of this; resolve it before writing `backend/app/transcription.py`.

---

## How to update this document

When a decision is made, replace the "Undecided" row in the table at the top with the chosen option, move the rationale into a short "Decision: <date>" footnote at the end of the relevant section, and link the commit/PR that locked it in. Do not delete the trade-off content — future-us will want to know why we chose what we chose.
