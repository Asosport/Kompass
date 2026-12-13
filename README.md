# Kompass

**AI Engagement Copilot for Consulting Projects**

> **Status: complete (v1.0.0).** Kompass started as a 4-week prototype built
> during our internship at Sogeti (part of Capgemini). It has since been fully
> reworked into a finished, deployable 1.0: working live transcription, saved
> meetings, access control, and a one-command Docker setup. Active development
> is paused for now; bugs may still get fixed. See [`CHANGELOG.md`](CHANGELOG.md)
> for everything that changed.

![Kompass during a meeting: live transcript and prioritized clarifying questions](docs/images/live-meeting.jpg)

> **Browser:** Chrome or Edge required for live audio capture (`getUserMedia` + `getDisplayMedia`).
> **Demo:** See [`docs/DEMO_SCRIPT.md`](docs/DEMO_SCRIPT.md).

Kompass sits alongside a consultant's existing tools (Teams, Outlook, Azure DevOps) and automates the admin work across the project lifecycle — from kickoff meeting to final delivery. AI drafts, human approves.

---

## The Problem

Consultants spend hours on low-leverage admin: writing follow-up emails, status updates, project plans, and final reports. They also burn meetings trying to pin down vague client requirements. Kompass fixes both.

**Validated with 5 Sogeti consultants: 4 out of 5 confirmed the pain.**

## What It Does

1. **Listens** — Transcribes meetings, ingests shared documents
2. **Clarifies** — Surfaces prioritized questions before the meeting ends so gaps get closed while the client is still in the room
3. **Drafts** — Generates client follow-up emails, internal team briefs, and project plans
4. **Plans** — Creates tasks, milestones, and assigns them to team members
5. **Updates** — Drafts weekly status updates from project activity

The Clarification Agent is the hero feature — real-time meeting intelligence that identifies what you forgot to ask.

![After the meeting: drafted follow-up email, milestones and tasks with owners](docs/images/after-meeting.jpg)

## Architecture

```
React frontend (Vite + Tailwind)
   │  mic / tab audio ── AudioWorklet ── WebSocket /ws/audio/{id} ──┐
   │  agent events  ◄────────────── SSE /api/meetings/{id}/stream ──┤
   ▼                                                                 ▼
FastAPI backend
  ├── Transcription ─── faster-whisper, chunks cut at speech pauses
  ├── Orchestrator
  │     live:  clarifier rounds in the background (never block transcription)
  │     after: synthesizer -> (communicator || planner) -> matcher -> status
  ├── Documents ─── PDF/DOCX/text -> chunks -> Qdrant (per-meeting filter)
  ├── Store ─────── SQLite: meetings, every event, documents (replayable)
  └── LLM layer ─── Claude structured outputs (Sonnet 5.5 + Haiku 5.5)
```

A run lives on the server, not in the browser tab. Closing or reloading the
page does not stop it: the page re-attaches (or replays a finished meeting
from SQLite) on load. Every event is stored, so a reopened meeting is rebuilt
by the same reducer that drew it live.

## Tech Stack

| Layer | Choice |
|---|---|
| Backend | Python, FastAPI |
| LLM (reasoning) | Claude Sonnet 5.5 (structured outputs) |
| LLM (cheap tasks) | Claude Haiku 5.5 |
| Transcription | faster-whisper, local, pause-aligned chunks |
| Orchestration | Custom async orchestrator + Pydantic |
| Vector DB | Qdrant (Docker), in-memory fallback |
| Embeddings | fastembed `bge-small-en-v1.5` (local ONNX, semantic); hash fallback |
| Persistence | SQLite (`backend/data/kompass.db`) |
| Auth | One shared access token (`API_TOKEN`) |
| Document parsing | pypdf, python-docx |
| Frontend | React, Tailwind |
| Real-time | WebSocket (audio in), Server-Sent Events (events out) |
| Output formats | python-docx, .eml drafts |

## Run it (Docker, recommended)

Needs only Docker. Everything runs in one container on one port, with the
Whisper and embedding models baked into the image.

```powershell
Copy-Item .env.example .env     # macOS/Linux: cp .env.example .env
# Edit .env: set API_TOKEN (any long random string) and ANTHROPIC_API_KEY
docker compose up -d --build
```

Open **http://localhost:8000**, enter the `API_TOKEN` when asked, done.

- First build takes a few minutes (it downloads the models); later starts take seconds.
  The image is about 1.2 GB on disk (under 400 MB to download): the speech
  engine, the embedding engine and their models, so it works offline.
- Meetings live in the `kompass_data` Docker volume and survive restarts and upgrades.
- By default Kompass only listens on `127.0.0.1`. Use Chrome or Edge.
- Only run one `kompass` container per database: running meetings live in
  that process's memory.

### Check your Anthropic key

Without `ANTHROPIC_API_KEY` everything still runs, but every result is
placeholder text, and the app says so in a yellow banner. With a key:

```bash
docker compose exec kompass python -m app.selftest
```

It makes one tiny call per model (a fraction of a cent) and prints `OK` or
the reason it failed: key rejected, model not available to your account, no
credit, rate limit, or network. If a call fails during a real meeting, the
meeting still finishes, and the banner says which parts are placeholders and why.

### Put it on a server (HTTPS)

Browsers only allow the microphone on `localhost` or HTTPS. The `https`
profile adds Caddy, which gets and renews a free Let's Encrypt certificate:

1. Point a domain (e.g. `kompass.example.com`) at the server and open ports 80 and 443.
2. In `.env`, set `KOMPASS_DOMAIN=kompass.example.com`.
3. Run `docker compose --profile https up -d --build` and open `https://kompass.example.com`.

Using your own proxy instead? Forward to port 8000, allow WebSockets on
`/ws/`, and don't buffer `/api/meetings/*/stream` (Server-Sent Events).

### Back up meetings

Safe while Kompass is running (a plain file copy can catch the database mid-write):

```bash
docker compose exec kompass python -c "import sqlite3; sqlite3.connect('/data/kompass.db').backup(sqlite3.connect('/data/kompass-backup.db'))"
docker compose cp kompass:/data/kompass-backup.db ./kompass-backup.db
```

To restore, stop Kompass and copy the file back to `/data/kompass.db`.

### More settings

- Any variable from `backend/.env.example` can go in `.env`, for example
  `WHISPER_MODEL=small` on a machine with 8+ cores (then rebuild with
  `docker compose build --build-arg WHISPER_MODEL=small`).
- Upgrading Qdrant by more than one minor version can make it refuse its old
  storage. Vectors are only a search index: delete the `qdrant_data` volume
  and re-upload documents if that happens.

## Development

### Prerequisites

- Python 3.11+
- Node.js 18+
- Docker (only for Qdrant, optional)

### Backend

```powershell
cd backend
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt

# Optional, from repo root: Qdrant on localhost:6333
docker compose -f docker-compose.dev.yml up -d
uvicorn app.main:app --reload --port 8000
```

> On macOS/Linux, activate the venv with `source venv/bin/activate` instead.

### Frontend

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173 (Vite proxies the API to port 8000).

### Environment Variables

Copy the example file and fill in your keys:

```powershell
Copy-Item backend\.env.example backend\.env
```

Variables (see [`backend/.env.example`](backend/.env.example) for every option):

```env
ANTHROPIC_API_KEY=sk-ant-...   # without it, every agent returns stub output
API_TOKEN=some-long-random-string  # set this anywhere but your own laptop
QDRANT_HOST=localhost          # optional: falls back to an in-memory store
QDRANT_PORT=6333
```

With `API_TOKEN` set, every `/api` call needs `Authorization: Bearer <token>`
and the audio socket needs `?token=<token>`. The frontend asks for the token
once and keeps it in the browser's localStorage. `/health` stays open.

### Tests and lint

```bash
cd backend && ruff check . && pytest
cd frontend && npx tsc --noEmit
```

Optional frontend (see [`frontend/.env.example`](frontend/.env.example)):

```env
VITE_API_BASE=http://localhost:8000
VITE_WS_URL=ws://localhost:8000/ws/audio
```

## API routes

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/health` | Health check: LLM key set, auth on, embedding backend (no token needed) |
| POST | `/api/meetings/{id}/stream` | Start a run and stream it as SSE. Body: `{transcript, live, team}`. 409 if the id already ran |
| GET | `/api/meetings/{id}/stream` | Replay a stored meeting, then follow it live if it is still running |
| GET | `/api/meetings` | List meetings (newest first) |
| GET | `/api/meetings/{id}` | One meeting: title, mode, status, team |
| DELETE | `/api/meetings/{id}` | Delete a finished meeting, its events, documents and vectors |
| WS | `/ws/audio/{id}` | Framed 16 kHz PCM from the browser (live mode) |
| POST | `/api/meetings/{id}/live/stop` | End live audio; drafts are generated and streamed |
| POST | `/api/meetings/{id}/live/inject-demo` | Feed the bundled demo WAV through the live pipeline |
| GET | `/api/live/health` | Whisper model + demo audio check |
| POST | `/api/meetings/{id}/documents` | Upload PDF, DOCX or text for context (20 MB max) |
| GET | `/api/meetings/{id}/documents` | Documents stored for a meeting |

Meeting ids are 1-64 characters of `[A-Za-z0-9_-]`. The frontend generates a
random one per meeting; `/?m=<id>` opens a specific meeting.

## Project Structure

```
kompass/
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI app (routers, lifespan, serves the built UI)
│   │   ├── routes/              # audio_ws, meetings, documents
│   │   ├── meeting_hub.py       # Live session: audio in, events out
│   │   ├── store.py             # SQLite: meetings, events, documents
│   │   ├── auth.py              # Shared API_TOKEN check
│   │   ├── llm.py               # Single structured-output LLM layer
│   │   ├── selftest.py          # python -m app.selftest: checks your Anthropic key
│   │   ├── documents.py         # Document parsing, chunking, retrieval
│   │   ├── embeddings.py        # fastembed (semantic), hash fallback
│   │   ├── dedup.py             # Clarification question dedup
│   │   ├── sse.py               # SSE encoding
│   │   ├── agents/
│   │   │   ├── clarifier.py     # Live clarification questions
│   │   │   ├── synthesizer.py   # Project understanding
│   │   │   ├── communicator.py  # Email + brief drafts
│   │   │   ├── planner.py       # Task + milestone generation
│   │   │   ├── matcher.py       # Task assignment (roster or roles)
│   │   │   └── status.py        # Status update + .docx
│   │   ├── orchestrator.py      # Agent coordination
│   │   ├── transcription.py     # faster-whisper with pause-aligned chunks
│   │   └── vectorstore.py       # Qdrant / in-memory store
│   ├── tests/
│   ├── requirements.txt
│   └── requirements-dev.txt
├── frontend/
│   ├── src/
│   │   ├── components/
│   │   ├── pages/
│   │   └── App.tsx
│   └── package.json
├── data/
│   └── sample_meetings/         # Sample transcript (synthetic)
├── deploy/Caddyfile             # HTTPS profile
├── docs/
│   ├── TASK_BACKLOG.md          # Who built what, week by week
│   ├── TECH_STACK.md
│   └── DEMO_SCRIPT.md
├── Dockerfile
├── docker-compose.yml
└── README.md
```

## Known limits

- **Auth is one shared secret**, not per-user accounts. Fine for one team; anything wider needs SSO in front of it. Anyone with the token sees every meeting.
- **A server restart interrupts running meetings.** Finished meetings survive; a meeting that was mid-run is marked `interrupted` and keeps whatever it produced so far.
- **SQLite means one backend process.** Runs live in that process's memory; running two workers behind a load balancer would split them. Move to Postgres and a shared queue before scaling out.
- **Local Whisper `base` on CPU** handles clear speech (a vocabulary prompt, `WHISPER_VOCABULARY`, fixes product names), but struggles with accents and crosstalk. `small` is more accurate but runs at about half realtime per channel on 4 cores, too tight for two live channels; use it on 8+ cores or a GPU. A streaming speech-to-text service is the bigger upgrade.
- **Semantic embeddings download a ~70 MB model** on first start (cached afterwards). Offline machines fall back to lexical hash embeddings automatically; `/health` says which one is active.
- **Speakers are channels, not people:** `consultant` is your mic, `client` is the shared meeting window. In-room meetings on one mic are all `consultant`.

## Contributing

See [`CONTRIBUTING.md`](CONTRIBUTING.md) for the branching model and PR workflow. Open tech-stack trade-offs are tracked in [`docs/TECH_STACK.md`](docs/TECH_STACK.md).

## Team

Built by Lawer & Melvin during our internship at Sogeti, part of Capgemini.
Thanks to the Sogeti consultants who tested the idea and gave feedback.

## License

All rights reserved. See [`LICENSE`](LICENSE).
