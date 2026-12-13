# Changelog

## Unreleased

- Fix: an empty `ANTHROPIC_API_KEY=` (as shipped in `.env.example`) counted as a
  key, so every Claude call failed instead of showing the "no key" banner.
  Blank values now mean "not set", and pasted keys are trimmed.
- README screenshots; CONTRIBUTING and issue templates updated for a public repo.

## 1.0.0 (2026-12-13)

First release you can deploy and hand to a team.

### Run it

- One Docker image: API, UI and models on port 8000. `docker compose up -d --build`.
- Whisper and the embedding model are baked into the image, so it starts in
  seconds and works offline (except the Anthropic API). About 1.2 GB on
  disk, under 400 MB to download.
- HTTPS for servers: `docker compose --profile https up -d` with
  `KOMPASS_DOMAIN` set adds Caddy and a Let's Encrypt certificate.
- `python -m app.selftest` checks the Anthropic key and both models.

### New

- Meetings are saved (SQLite): every event, the team and uploaded documents.
  Runs continue when the tab closes; reloading reconnects or replays.
- History page: open or delete past meetings. **New meeting** button.
- Shared access token (`API_TOKEN`) on every API call and the audio socket.
- Semantic embeddings (fastembed, bge-small) for document retrieval and for
  catching rephrased duplicate questions. Falls back to lexical hashing.
- Whisper vocabulary hints (`WHISPER_VOCABULARY`) so product names come out right.
- Team roster: tasks are assigned to named people instead of generic roles.
- Follow-up email as a real `.eml` draft; status update as `.docx`.
- When Claude calls fail (bad key, unknown model, no credit) or no key is
  set, the meeting says so in a banner instead of quietly showing
  placeholder text.

### Fixed

- Live audio never reached the server (frames with an odd byte offset threw
  in the browser). Capture now uses an AudioWorklet over a WebSocket, with a
  ScriptProcessor fallback if the worklet won't load or goes silent.
- Ending a live meeting threw away the drafts that were still being written.
- Document search leaked between meetings; it is now scoped per meeting.
- Embeddings differed between processes (salted `hash()`), and reordered
  sentences scored 0 similarity.
- Clarifier asked the same questions round after round.
- Plan generation could produce dependency cycles and string week numbers.
- CI was red since May (lint and type errors). It now lints, formats, tests,
  type-checks, builds the frontend and builds the Docker image.

### Known limits

See the README's "Known limits": shared-secret auth (no per-user accounts),
one backend process per database, and local Whisper accuracy on CPU.
