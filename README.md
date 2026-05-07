# Kompass

> Status: Pre-implementation. The architecture and directory layout below describe the target structure — code will land in subsequent commits.

**AI Engagement Copilot for Consulting Projects**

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
React Frontend (Tailwind + shadcn/ui)
        │
        │ SSE (streaming)
        ▼
FastAPI Backend
  ├── Listener Agent ─── transcript + document extraction
  ├── Clarification Agent ─── prioritized questions (hero feature)
  ├── Synthesizer Agent ─── project understanding
  ├── Communicator Agent ─── email + brief drafts
  ├── Planner Agent ─── tasks + milestones
  ├── Team Matcher Agent ─── task assignment
  └── Status Agent ─── weekly updates
        │
   ┌────┴────┐
   │ Qdrant  │  LLM APIs (Claude Sonnet 4.5 + GPT-4o-mini)
   └─────────┘
```

## Tech Stack

| Layer | Choice |
|---|---|
| Backend | Python, FastAPI |
| LLM (reasoning) | Claude Sonnet 4.5 |
| LLM (cheap tasks) | GPT-4o-mini / Haiku |
| Transcription | Whisper or Azure Speech |
| Orchestration | LangGraph or custom + Pydantic |
| Vector DB | Qdrant (Docker) |
| Document parsing | unstructured.io |
| Frontend | React, Tailwind, shadcn/ui |
| Real-time | Server-Sent Events |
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
pip install -r requirements.txt

docker run -d -p 6333:6333 qdrant/qdrant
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

Required variables (see [`backend/.env.example`](backend/.env.example)):

```env
ANTHROPIC_API_KEY=sk-ant-...
OPENAI_API_KEY=sk-...
QDRANT_HOST=localhost
QDRANT_PORT=6333
```

## Project Structure

```
kompass/
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI app + SSE endpoints
│   │   ├── agents/
│   │   │   ├── listener.py      # Transcript extraction
│   │   │   ├── clarifier.py     # Clarification generation
│   │   │   ├── synthesizer.py   # Project understanding
│   │   │   ├── communicator.py  # Email + brief drafts
│   │   │   ├── planner.py       # Task + milestone generation
│   │   │   ├── matcher.py       # Team task assignment
│   │   │   └── status.py        # Weekly update generation
│   │   ├── orchestrator.py      # Agent coordination
│   │   ├── transcription.py     # Whisper / Azure Speech
│   │   └── vectorstore.py       # Qdrant operations
│   ├── requirements.txt
│   └── .env
├── frontend/
│   ├── src/
│   │   ├── components/
│   │   ├── pages/
│   │   └── App.tsx
│   └── package.json
├── data/
│   └── sample_meetings/         # Test audio files
├── docs/
│   ├── PROJECT_BRIEF.md
│   ├── WEEK_PLAN.md
│   ├── TASK_BACKLOG.md
│   ├── TECH_STACK.md
│   └── DEMO_SCRIPT.md
└── README.md
```

## Contributing

See [`CONTRIBUTING.md`](CONTRIBUTING.md) for the branching model and PR workflow. Open tech-stack trade-offs are tracked in [`docs/TECH_STACK.md`](docs/TECH_STACK.md).

## Team

Built during a 4-week Sogeti internship (Weeks 18–21) by a team of 2 (Lawer & Melvin).

## License

Internal project — Sogeti / Capgemini.
