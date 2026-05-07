# Contributing to Kompass

Two people, four weeks, one demo. The workflow below is intentionally lightweight — just enough structure to keep `main` demoable and give us a real PR history at handover.

## Branching model

We use **trunk-based development** with short-lived feature branches.

- `main` is always demoable. Don't push anything that breaks the demo path.
- Branches live for hours to a few days, not weeks. If a branch is older than three days, rebase or merge it.
- One person can self-merge their own PR. The other person should skim within 24 hours on shared paths.

### Branch naming

Prefix with the change type, then a short kebab-case scope:

| Prefix | Use for | Example |
|---|---|---|
| `feat/` | New feature or agent | `feat/clarifier-agent` |
| `fix/` | Bug fix | `fix/sse-stream-disconnect` |
| `docs/` | Documentation only | `docs/week-plan` |
| `chore/` | Tooling, deps, config | `chore/bump-fastapi` |
| `refactor/` | No behavior change | `refactor/extract-llm-client` |

## When a PR is required

PRs are **required** for changes inside any of these paths:

- `backend/app/`
- `frontend/src/`
- `.github/workflows/`

Direct commits to `main` are **fine** for:

- `README.md` and other top-level docs
- Anything inside `docs/`
- `.gitignore`, `.env.example`
- Sample data inside `data/`

When in doubt, open a PR.

## Commit messages

Use conventional commit subjects in the imperative mood:

- `feat: add clarifier agent prompt template`
- `fix: handle empty transcript in synthesizer`
- `docs: explain orchestration trade-offs in TECH_STACK`
- `chore: add ruff to dev dependencies`
- `refactor: split orchestrator into agent runner + dispatcher`

Body is optional but encouraged for the *why* when it's not obvious from the diff.

## PR process

1. Branch off the latest `main`.
2. Open a PR early — even draft PRs help us see what's in flight.
3. Fill in the PR template (it's short).
4. CI must be green (`backend` and `frontend` jobs run automatically once those folders exist).
5. **Squash merge** to `main` — keeps history linear and revertible.
6. Delete the branch after merging.

## Secrets

Never commit `.env`, API keys, transcripts, or client documents. The `.gitignore` covers the obvious cases; double-check before pushing if you've been working with real data.

## Questions

Ping in our Teams chat — async is fine.
