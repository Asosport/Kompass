# Kompass — 5-minute demo script

## Prerequisites

- **Browser:** Chrome or Edge (required for `getUserMedia` + `getDisplayMedia`)
- **Easiest:** copy `.env.example` to `.env`, set `API_TOKEN` and `ANTHROPIC_API_KEY`, run `docker compose up -d --build`, open http://localhost:8000 and skip the rest of this section.
- **Dev setup instead:** Qdrant via `docker compose -f docker-compose.dev.yml up -d` (optional), backend venv with `pip install -r requirements.txt` and `backend/.env`, frontend `npm install`.

```powershell
# Terminal 1
docker compose -f docker-compose.dev.yml up -d
cd backend
.\venv\Scripts\Activate.ps1
uvicorn app.main:app --reload --port 8000

# Terminal 2
cd frontend
npm run dev
```

Open http://localhost:5173 (dev) or http://localhost:8000 (Docker)

## Demo A — Sample transcript (fastest)

1. Click **New meeting** if the page shows a meeting that already ran
2. Click **Load sample transcript**
3. (Optional) Upload a PDF under **Meeting documents**
4. Click **Run transcript**
5. Watch **Live clarifications** populate with priority badges
6. When **Run complete** appears, open **Review drafts** and **View plan**
7. **Download .eml** and **Download weekly .docx**

## Demo B — Live audio

1. Click **Start live run** (starts SSE subscription)
2. **Start mic** and/or **Share window** for client audio
3. Speak for 30+ seconds (Whisper needs ~5s chunks)
4. **Live transcript** and clarifications update
5. Click **Stop** on audio, then **Stop stream** when done
6. Review drafts and plan as in Demo A

## Talking points

- Hero feature: real-time clarification questions before the meeting ends
- AI drafts emails, briefs, plan, assignments, weekly status — human approves
- EU-friendly path: local Whisper chunks; optional Qdrant for document context

## Troubleshooting

| Issue | Fix |
|-------|-----|
| SSE connection failed | Backend not running on :8000 |
| No clarifications | Check `ANTHROPIC_API_KEY` in `backend/.env` |
| No live transcript | Need ~5s of audio per chunk; check mic permissions |
| Qdrant warning in logs | Run `docker compose -f docker-compose.dev.yml up -d` or accept in-memory fallback |
