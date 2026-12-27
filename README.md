# Wedge

**Enter a product idea and get the recurring complaints users have about its competitors, each backed by real quotes.**

[![Tests](https://github.com/jdavi977/Trend-Insight-Engine/actions/workflows/test.yml/badge.svg)](https://github.com/jdavi977/Trend-Insight-Engine/actions/workflows/test.yml)
[![Live demo](https://img.shields.io/badge/demo-live-brightgreen)](https://trend-insight-engine.vercel.app)
![React](https://img.shields.io/badge/React_19-20232A?logo=react&logoColor=61DAFB)
![Python](https://img.shields.io/badge/Python-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![Supabase](https://img.shields.io/badge/Supabase-3FCF8E?logo=supabase&logoColor=white)

| Home | New run | All runs | Result |
| :--: | :-----: | :------: | :----: |
| <img src="docs/home.png" width="200" alt="Home page: what Wedge does and the most recent runs"> | <img src="docs/new-run.png" width="200" alt="New Run page: the idea form, with a note that live runs are off in the demo"> | <img src="docs/runs.png" width="200" alt="All Runs page: every completed run, newest first"> | <img src="docs/result.png" width="200" alt="Result page: quote coverage and the ranked gaps, with the competitors each one appears in"> |

The [live demo](https://trend-insight-engine.vercel.app) is read-only: you can browse completed runs, but starting one spends real API quota. To try your own idea, [run it locally](#running-locally).

## Features

- **Pre-flight review:** Wedge proposes competing apps and videos for your idea, and you edit the list before the full pipeline runs.
- **Real user feedback:** each run fetches App Store reviews and YouTube comments instead of relying on what a model remembers.
- **Idea-blinded extraction:** the step that pulls out complaints never sees your idea, so it can't favour complaints that flatter it.
- **Grounded gaps:** every gap cites at least two user quotes from the run. Gaps that don't are dropped, so a run can come back empty.
- **Spread:** each gap shows how many competitors it appears in, so you can tell a shared problem from a single app's.
- **Redacted quotes:** emails, phone numbers, handles and detected names are removed before quotes are stored.

## Tech stack

| Layer    | Tools                                                    |
| -------- | -------------------------------------------------------- |
| Frontend | React 19, Vite, React Router                             |
| Backend  | Python, FastAPI, Pydantic, spaCy                         |
| LLM      | OpenAI `gpt-4o`                                          |
| Data     | Supabase (PostgreSQL)                                    |
| Sources  | YouTube Data API, iTunes Search and RSS reviews          |
| Testing  | pytest                                                   |
| Tooling  | GitHub Actions, ESLint                                   |
| Hosting  | Vercel (frontend), Render (API), Supabase (database)     |

## Architecture

```mermaid
flowchart LR
    U[Browser<br/>React] -->|idea| API[FastAPI]
    API --> PRE[Pre-flight<br/>find and rank competitors]
    PRE -->|you review and approve| ING[Ingestion<br/>reviews and comments]
    ING --> EXT[Extraction<br/>per source, idea-blinded]
    EXT --> RED[Redaction<br/>regex and spaCy]
    RED --> SYN[Synthesis<br/>grounded, ranked gaps]
    SYN --> DB[(PostgreSQL)]
    DB -->|results| API
```

Pre-flight runs inside the request. Once you approve the competitors, the rest runs as a background job while the browser polls for the result. Sources are processed concurrently and retried once on failure. A run still completes if at least 70% of its sources succeed, and the result names the ones that failed.

### Data model

```mermaid
erDiagram
    idea_runs ||--o{ gaps : "produces"

    idea_runs { uuid id text idea idea_run_status status jsonb competitors_json jsonb quotes_json jsonb coverage_json timestamptz created_at }
    gaps { uuid run_id text gap_id text gap integer spread jsonb evidence_quote_ids_json integer ordinal }
```

A run moves through `pending`, `preflight_ready` and `running`, and ends as `done` or `failed`.

## Project structure

```
app/         FastAPI backend (start with pipeline.py, which reads top to bottom)
frontend/    React app (pages, components, styles)
supabase/    Database schema
tests/       Backend tests
.github/     CI workflow
```

## Running locally

Requirements: [Python](https://www.python.org/) 3.11+, [Node.js](https://nodejs.org/) 20.19+ or 22.12+, a [Supabase](https://supabase.com/) project, an [OpenAI API key](https://platform.openai.com/api-keys) with billing enabled, and a [YouTube Data API v3](https://console.cloud.google.com/apis/library/youtube.googleapis.com) key.

```bash
git clone https://github.com/jdavi977/Trend-Insight-Engine.git
cd Trend-Insight-Engine

python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env      # then fill in the values below

cd frontend
npm install
echo "VITE_API_BASE=http://localhost:8000" > .env
```

Fill in the root `.env`:

| Variable                    | Where to find it                                      |
| --------------------------- | ----------------------------------------------------- |
| `OPENAI_KEY`                | OpenAI dashboard, under API keys                      |
| `YOUTUBE_API`               | Google Cloud console, under Credentials               |
| `SUPABASE_URL`              | Supabase project settings                             |
| `SUPABASE_SERVICE_ROLE_KEY` | Supabase project settings (secret, server-side only)  |

Create the tables by running [supabase/schema.sql](supabase/schema.sql) in the Supabase SQL Editor. To start new runs, `DEMO_READ_ONLY` in [app/config/settings.py](app/config/settings.py) must be `False`. When it's `True`, as on the public demo, the API only serves completed runs.

Then start each half in its own terminal, from the project root:

```bash
uvicorn app.main:app --reload     # http://localhost:8000 (with .venv active)
cd frontend && npm run dev        # http://localhost:5173
```

## Testing and CI

Each pull request and push to `master` runs the backend test suite with pytest. External services are mocked, so the tests make no paid API calls.

Run the tests locally with `python -m pytest` (the variables in `.env` must be set, but placeholder values work). Lint the frontend with `npm run lint` from `frontend/`.
