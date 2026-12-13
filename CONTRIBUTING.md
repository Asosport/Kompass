# Contributing to Kompass

Kompass is complete at 1.0 and not under active development. Bug reports
are welcome as issues; fixes may still land.

## Reporting a bug

Open an issue with the bug template. Include what you did, what you
expected, what happened, and the output of `curl localhost:8000/health`.
Never paste your `ANTHROPIC_API_KEY`, `API_TOKEN`, or real meeting content.

## Making a change

1. Branch off `main` with a short prefixed name: `fix/sse-reconnect`,
   `feat/...`, `docs/...`, `chore/...`, `refactor/...`.
2. Keep commits small, with imperative subjects (`fix: handle empty transcript`).
3. Run the checks before opening a pull request:

   ```bash
   cd backend && ruff check . && ruff format --check . && pytest
   cd frontend && npx tsc --noEmit && npm run build
   ```

4. Open a pull request using the template. CI (`backend`, `frontend`,
   `docker`) must be green before it is merged.

## Secrets and data

Never commit `.env` files, API keys, real transcripts, or client documents.
The sample transcript in `data/sample_meetings/` is synthetic.
