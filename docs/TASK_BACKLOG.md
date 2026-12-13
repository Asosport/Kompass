# Task Backlog

Single source of truth for what Lawer and Melvin are working on. Keep it short, keep it current.

## How to use this file

- Tick a checkbox only when the task is **merged into `main`**, not when the PR opens.
- Before you start a task, move it from its weekly `Backlog` into the `In Progress` section near the top, with your handle and branch name.
- Add new tasks at the bottom of the relevant week's `Backlog`. Don't reorder existing items.
- Only **one person edits this file per PR**. If you both need to update it, do it via separate PRs and rebase.
- If this file keeps causing merge conflicts, that's the signal to switch to GitHub Issues + a Project board.

## Ownership map

| Area | Owner | Files |
|---|---|---|
| Frontend (React, Tailwind, SSE + WebSocket clients) | `@melvin` | `frontend/**` |
| FastAPI shell + SSE endpoints | `@lawer` | `backend/app/main.py`, `backend/app/routes/**` |
| Orchestrator (agent coordination) | `@melvin` | `backend/app/orchestrator.py` |
| Documents (parsing, retrieval) | `@lawer` | `backend/app/documents.py` |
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

## In Progress

- _none_

## Week 18 — Foundations

### Week 18 Done

- [x] Repo created with README, .gitignore, PR template, CI workflow
- [x] @lawer Repo scaffolding: create `backend/`, `frontend/`, `data/sample_meetings/` skeletons
- [x] @lawer `backend/requirements.txt` with FastAPI, Pydantic, qdrant-client, anthropic, openai, unstructured, python-docx
- [x] @lawer `backend/app/main.py` FastAPI app with `/health` and SSE endpoints
- [x] @melvin Frontend shell: Vite + React + Tailwind, meeting UI wired up
- [x] @lawer `docker-compose.yml` for Qdrant on port 6333
- [x] @lawer `backend/.env.example` with API keys and Qdrant settings
- [x] @lawer Confirm CI passes on backend + frontend

## Week 19 — Core agents

### Week 19 Done

- [x] @lawer `backend/app/transcription.py` — faster-whisper streaming
- [x] @lawer `backend/app/vectorstore.py` — Qdrant + in-memory fallback
- [x] @lawer `backend/app/agents/listener.py` — streaming + document ingestion + vector upsert
- [x] @melvin `backend/app/agents/clarifier.py` — prioritized questions + thin-transcript guard
- [x] @melvin `backend/app/orchestrator.py` — debounced re-clarify loop + dedup
- [x] @melvin Frontend: meeting view + live audio capture + SSE panel
- [x] @lawer Sample meeting transcript in `data/sample_meetings/`
- [x] @lawer `/ws/audio/{meeting_id}` framed PCM WebSocket
- [x] @melvin Transcription: chunked faster-whisper (see TECH_STACK.md)

## Week 20 — Output agents

### Week 20 Done

- [x] @lawer `backend/app/agents/synthesizer.py`
- [x] @lawer `backend/app/agents/communicator.py` — emails, briefs, `.eml`
- [x] @melvin `backend/app/agents/planner.py`
- [x] @melvin `backend/app/agents/matcher.py` — LLM role assignments
- [x] @lawer `backend/app/agents/status.py` — weekly update + `.docx`
- [x] @melvin Frontend: drafts review screen (`/drafts`)
- [x] @melvin Frontend: plan + tasks screen (`/plan`)

## Week 21 — Polish and demo

### Week 21 Done

- [x] @melvin End-to-end run on sample meeting (`kickoff_transcript.txt`)
- [x] @lawer Bug bash / integration fixes (WS framing, SSE contract)
- [x] @lawer Final README pass + handover notes
- [x] @melvin Demo script in `docs/DEMO_SCRIPT.md`
- [ ] @melvin Internal demo to the 5 Sogeti consultants who validated the problem

## Branching cheatsheet

- One branch per task. Name it `<handle>/<short-slug>`, e.g. `melvin/clarifier-agent`, `lawer/frontend-shell`.
- `git pull origin main` before you start. Don't push to `main`.
- Open a PR even for small stuff so the other person sees it.
- Keep PRs small and frequent. One agent per PR is a good rule of thumb.
