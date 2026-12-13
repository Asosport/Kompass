# Kompass

**AI Engagement Copilot for Consulting Projects**

> **Browser:** Chrome or Edge required for live audio capture (`getUserMedia` + `getDisplayMedia`).
> **Demo:** See [`docs/DEMO_SCRIPT.md`](docs/DEMO_SCRIPT.md).

Kompass sits alongside a consultant's existing tools (Teams, Outlook, Azure DevOps) and automates the admin work across the project lifecycle — from kickoff meeting to final delivery. AI drafts, human approves.

---

## The Problem

Consultants spend hours on low-leverage admin: writing follow-up emails, status updates, project plans, and final reports. They also burn meetings trying to pin down vague client requirements. Kompass fixes both.

**Validated with 5 Sogeti consultants — 4 out of 5 confirmed the pain.**

## What It Does

1. **Listens** — Transcribes meetings, ingests shared documents
2. **Clarifies** — Surfaces prioritized questions before the meeting ends so gaps get closed while the client is still in the room
3. **Drafts** — Generates client follow-up emails, internal team briefs, and project plans
4. **Plans** — Creates tasks, milestones, and assigns them to team members
5. **Updates** — Drafts weekly status updates from project activity

The Clarification Agent is the hero feature — real-time meeting intelligence that identifies what you forgot to ask.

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
  └── LLM layer ─── Claude structured outputs (Sonnet 5.5 + Haiku 5.5)
```

## Tech Stack

| Layer | Choice |
|---|---|
| Backend | Python, FastAPI |
| LLM (reasoning) | Claude Sonnet 5.5 (structured outputs) |
| LLM (cheap tasks) | Claude Haiku 5.5 |
| Transcription | faster-whisper, local, pause-aligned chunks |
| Orchestration | Custom async orchestrator + Pydantic |
| Vector DB | Qdrant (Docker), in-memory fallback |
| Embeddings | Local feature hashing (no API key, lexical only) |
| Document parsing | pypdf, python-docx |
| Frontend | React, Tailwind |
| Real-time | WebSocket (audio in), Server-Sent Events (events out) |
| Output formats | python-docx, .eml drafts |

## Getting Started

### Prerequisites

- Python 3.11+
- Node.js 18+
- Docker

### Backend

```powershell
cd backend
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt

# From repo root:
docker compose up -d
uvicorn app.main:app --reload --port 8000
```

> On macOS/Linux, activate the venv with `source venv/bin/activate` instead.

### Frontend

```bash
cd frontend
npm install
npm run dev
```

### Environment Variables

Copy the example file and fill in your keys:

```powershell
Copy-Item backend\.env.example backend\.env
```

Variables (see [`backend/.env.example`](backend/.env.example) for every option):

```env
ANTHROPIC_API_KEY=sk-ant-...   # without it, every agent returns stub output
QDRANT_HOST=localhost          # optional: falls back to an in-memory store
QDRANT_PORT=6333
```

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
| GET | `/health` | Health check (also reports whether an LLM key is set) |
| POST | `/api/meetings/{id}/stream` | SSE run. Body: `{transcript, live, team}` |
| WS | `/ws/audio/{id}` | Framed 16 kHz PCM from the browser (live mode) |
| POST | `/api/meetings/{id}/live/stop` | End live audio; drafts are generated and streamed |
| POST | `/api/meetings/{id}/live/inject-demo` | Feed the bundled demo WAV through the live pipeline |
| GET | `/api/live/health` | Whisper model + demo audio check |
| POST | `/api/meetings/{id}/documents` | Upload PDF, DOCX or text for context (20 MB max) |

Meeting ids are 1-64 characters of `[A-Za-z0-9_-]`; the frontend generates a random one per session.

## Project Structure

```
kompass/
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI app (routers, lifespan)
│   │   ├── routes/              # audio_ws, meetings, documents
│   │   ├── meeting_hub.py       # Live session: audio in, events out
│   │   ├── llm.py               # Single structured-output LLM layer
│   │   ├── documents.py         # Document parsing, chunking, retrieval
│   │   ├── embeddings.py        # Deterministic local embeddings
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
│   └── sample_meetings/         # Sample transcript
├── docs/
│   ├── TASK_BACKLOG.md
│   ├── TECH_STACK.md
│   └── DEMO_SCRIPT.md
└── README.md
```

## Known limits

- **No persistence and no auth.** Meetings live in memory and vanish on restart; anyone who can reach the API can use it. Both need deciding before real client use.
- **Local Whisper `base` on CPU** is fine for demos, weak for real meetings (accents, crosstalk). A streaming speech-to-text service would be the upgrade.
- **Embeddings are lexical**, not semantic: good for dedup and keyword retrieval, not paraphrase matching.
- **Speakers are channels, not people:** `consultant` is your mic, `client` is the shared meeting window. In-room meetings on one mic are all `consultant`.

## Contributing

See [`CONTRIBUTING.md`](CONTRIBUTING.md) for the branching model and PR workflow. Open tech-stack trade-offs are tracked in [`docs/TECH_STACK.md`](docs/TECH_STACK.md).

## Team

Built during a 4-week Sogeti internship (Weeks 18–21) by a team of 2 (Lawer & Melvin).

## License

Internal project — Sogeti / Capgemini.
