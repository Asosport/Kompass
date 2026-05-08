# Task Backlog

Single source of truth for what Lawer and Melvin are working on. Keep it short, keep it current.

## How to use this file

- Tick a checkbox only when the task is **merged into `main`**, not when the PR opens.
- Before you start a task, move it from its weekly `Backlog` into the `In Progress` section near the top, with your handle and branch name.
- Add new tasks at the bottom of the relevant week's `Backlog`. Don't reorder existing items.
- Only **one person edits this file per PR**. If you both need to update it, do it via separate PRs and rebase.
- If this file keeps causing merge conflicts, that's the signal to switch to GitHub Issues + a Project board.

## Ownership map

The architecture in [README.md](../README.md) splits cleanly along these lines. Stay inside your zone unless you've coordinated.

| Area | Owner | Files |
|---|---|---|
| Frontend (React, Tailwind, shadcn, SSE client) | `@melvin` | `frontend/**` |
| FastAPI shell + SSE endpoints | `@lawer` | `backend/app/main.py` |
| Orchestrator (agent coordination) | `@melvin` | `backend/app/orchestrator.py` |
| Listener Agent | `@lawer` | `backend/app/agents/listener.py` |
| Clarification Agent (hero feature) | `@melvin` | `backend/app/agents/clarifier.py` |
| Synthesizer Agent | `@lawer` | `backend/app/agents/synthesizer.py` |
| Communicator Agent | `@lawer` | `backend/app/agents/communicator.py` |
| Planner Agent | `@melvin` | `backend/app/agents/planner.py` |
| Team Matcher Agent | `@melvin` | `backend/app/agents/matcher.py` |
| Status Agent | `@lawer` | `backend/app/agents/status.py` |
| Vector store (Qdrant) | shared, coordinate | `backend/app/vectorstore.py` |
| Transcription (Whisper / Azure Speech) | shared, coordinate | `backend/app/transcription.py` |
| Requirements / dependencies | shared, coordinate | `backend/requirements.txt`, `frontend/package.json` |
| Docs | either | `docs/**`, `README.md` |

Replace `@<owner>` with `@lawer` or `@melvin` once you've agreed on the split.

## In Progress

Active work goes here. Format: `- @handle  Task name  (branch: handle/short-slug)`.

- _none yet_

## Week 18 — Foundations

### Week 18 Backlog

- [ ] @<owner>  Repo scaffolding: create `backend/`, `frontend/`, `data/sample_meetings/` skeletons
- [ ] @<owner>  `backend/requirements.txt` with FastAPI, Pydantic, qdrant-client, anthropic, openai, unstructured, python-docx
- [ ] @<owner>  `backend/app/main.py` FastAPI app with `/health` and one SSE endpoint stub
- [ ] @<owner>  Frontend shell: Vite + React + Tailwind + shadcn/ui, one empty page wired up
- [ ] @<owner>  `docker-compose.yml` (or run command) for Qdrant on port 6333
- [ ] @<owner>  `backend/.env.example` with `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `QDRANT_HOST`, `QDRANT_PORT`
- [ ] @<owner>  Confirm CI passes on a trivial backend + frontend change

### Week 18 Done

- [x] Repo created with README, .gitignore, PR template, CI workflow

## Week 19 — Core agents

### Week 19 Backlog

- [ ] @<owner>  `backend/app/transcription.py` — Whisper or Azure Speech wrapper, **streaming**: `async def stream_transcribe(chunks) -> AsyncIterator[TranscriptSegment]` with timestamps and `source` label (`consultant` / `client`)
- [ ] @<owner>  `backend/app/vectorstore.py` — Qdrant client + collection bootstrap + upsert/search helpers
- [ ] @<owner>  `backend/app/agents/listener.py` — **streaming** consumer of `TranscriptSegment`s, emits rolling `ListenerContext`; document ingestion via unstructured.io stays one-shot
- [ ] @<owner>  `backend/app/agents/clarifier.py` — prioritized clarification questions (hero feature)
- [ ] @<owner>  `backend/app/orchestrator.py` — wire Listener -> Clarifier, stream events; **debounced re-clarify loop** (every ~25s of new transcript or ~400 new tokens) with embedding-based dedup of already-emitted questions
- [ ] @<owner>  Frontend: meeting view with live clarification panel over SSE, **plus live audio capture** (mic via `getUserMedia` + system audio via `getDisplayMedia({ audio: true, video: true })`, two labelled streams sent over WebSocket as 16 kHz mono PCM chunks)
- [ ] @<owner>  One sample meeting recording dropped in `data/sample_meetings/` for manual testing
- [ ] @lawer  `backend/app/main.py` — add `/ws/audio/{meeting_id}` WebSocket endpoint for inbound PCM chunks (decided: A2 audio capture, see [TECH_STACK.md](TECH_STACK.md#4-audio-capture-path-browser-getusermedia--getdisplaymedia))
- [ ] @melvin  `docs/TECH_STACK.md` — resolve the Transcription decision with @lawer; the streaming trigger has fired (see [section 1](TECH_STACK.md#1-transcription--whisper-vs-azure-speech)). Choose between chunked `faster-whisper` (local, privacy-clean) and Azure Speech (true streaming, cloud) before either of you touches `transcription.py`

### Week 19 Done

## Week 20 — Output agents

### Week 20 Backlog

- [ ] @<owner>  `backend/app/agents/synthesizer.py` — project understanding from transcripts + docs
- [ ] @<owner>  `backend/app/agents/communicator.py` — client follow-up emails + internal briefs, `.eml` drafts
- [ ] @<owner>  `backend/app/agents/planner.py` — tasks + milestones
- [ ] @<owner>  `backend/app/agents/matcher.py` — assign tasks to team members
- [ ] @<owner>  `backend/app/agents/status.py` — weekly update generator, `.docx` output via python-docx
- [ ] @<owner>  Frontend: drafts review screen (approve/edit emails + briefs)
- [ ] @<owner>  Frontend: plan + tasks screen (milestones, assignees)

### Week 20 Done

## Week 21 — Polish and demo

### Week 21 Backlog

- [ ] @<owner>  End-to-end run on a real sample meeting from `data/sample_meetings/`
- [ ] @<owner>  Bug bash session — list issues here as sub-tasks
- [ ] @<owner>  Final README pass: setup steps verified on a clean machine
- [ ] @<owner>  Deploy / handover notes (where to run it, env vars, cost expectations)
- [ ] @<owner>  Demo script in `docs/DEMO_SCRIPT.md`
- [ ] @<owner>  Internal demo to the 5 Sogeti consultants who validated the problem

### Week 21 Done

## Branching cheatsheet

- One branch per task. Name it `<handle>/<short-slug>`, e.g. `melvin/clarifier-agent`, `lawer/frontend-shell`.
- `git pull origin main` before you start. Don't push to `main`.
- Open a PR even for small stuff so the other person sees it. The repo already has [.github/pull_request_template.md](../.github/pull_request_template.md) and [.github/workflows/ci.yml](../.github/workflows/ci.yml) so CI runs automatically.
- Keep PRs small and frequent. One agent per PR is a good rule of thumb.
- Avoid both editing the same file in the same day. Usual hot spots: `backend/app/main.py`, `backend/app/orchestrator.py`, `backend/requirements.txt`, `frontend/src/App.tsx`, this file.
