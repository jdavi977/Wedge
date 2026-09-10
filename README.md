# Wedge

> [ONE-LINE HOOK — what it does, for whom, in plain language.]
> <!-- e.g. "Enter a product idea and get the recurring, evidence-backed gaps
>      users report about the competitors already in that space." Avoid buzzwords;
>      a non-technical reader should get it on the first pass. -->

[![Live Demo](https://img.shields.io/badge/demo-live-brightgreen)]([DEMO_URL])
[![Tests](https://github.com/[USER]/[REPO]/actions/workflows/test.yml/badge.svg)](https://github.com/[USER]/[REPO]/actions/workflows/test.yml)

---

## Overview

**The problem.** 

Many ideas exist, and there is almost a definite certaintly that an idea is already being built upon.
Despite the many solutions there are for a problem, there are still complaints and requests real users need/want. To find these issues, builders would have to manually read hundreds of scattered reviews over different sources taking a long period of time.

**The approach.**

Submit an idea. A synchronous pre-flight classifies the idea and proposes competitors which the user will review and optionally edit before running. The pipeline would then pull real user feedback from different sources, extract painpoints, and synthesizes the pains that recure across multiple competitors into ranked gaps.

**Who it's for.** 

Solo founders and indie builders wanting to validate a product idea before commmiting to it.

---

## Why not just ask an AI chatbot?

> A chatbot gives you a plausible answer about your market. This gives you a
> falsifiable one — every gap traces back to two real user quotes, or it doesn't ship.

- **Idea-blinded.** In a chat, your idea is in context from token one, so the model
  finds gaps that flatter it. Here, extraction never sees the idea — only synthesis does.
- **Can return nothing.** Gaps that can't cite two verbatim quotes are rejected, so a
  thin result is real information, not a fluent paragraph.
- **Evidence is fetched, not recalled.** Real YouTube comments and App Store reviews per
  run, including ones written after any model's training cutoff — and recurrence is counted.
- **Runs persist.** Addressable at `GET /runs/:id`, so a result can be revisited and shared.

---

## Demo

<!-- This is the highest-value section on the page. Put a GIF here, not a wall
     of text. Record with peek/asciinema/QuickTime, keep it under ~20s, and
     show the real happy path: idea in → pre-flight review → gaps out.
     Store media in docs/media/ and commit it. -->

![Demo]([docs/media/demo.gif])

**Try it:** [DEMO_URL] · **Example run:** [LINK TO A COMPLETED PUBLIC RUN]

> **The live demo is read-only — you can browse runs, but not start one.**
> Every run spends real OpenAI and YouTube API quota on my account, so the
> deployed instance serves completed runs and refuses new ones. It isn't a
> disabled button: the public box is deployed with no model or ingestion keys at
> all, and `POST /runs` refuses with a `403` before it reaches the LLM.
>
> What's there is genuine pipeline output, not a mock — every gap still carries
> the verbatim user quotes it was derived from, so you can check the evidence
> rather than take my word for it.
>
> **To run the pipeline on your own idea**, clone the repo and supply your own
> API keys — see [Getting Started](#getting-started). It's the same code path;
> nothing about the demo is a special case.

<details>
<summary>Screenshots</summary>

| [Submit an idea] | [Pre-flight review] | [Gap results] |
|---|---|---|
| ![]([docs/media/new-run.png]) | ![]([docs/media/preflight.png]) | ![]([docs/media/results.png]) |

</details>

---

## Features

- **Pre-flight before you spend** — a run first classifies the idea and proposes
  competitors, with a signal-strength read, so you can edit the list or cancel
  before the pipeline runs.

- **Idea-blinded extraction** — pains come from what users actually said, not from your idea. 
  The per-source extractor receives only source metadata; only synthesis ever sees the idea.

- **Evidence-grounded gaps** — every gap cites at least two verbatim user
  quotes; gaps the model can't ground get rejected rather than shown.

---

## Architecture

```
[ React SPA ]
      |  POST /runs  { idea }
      v
[ FastAPI ] --> pre-flight (classify idea, rank competitors)  --(<=10s)--> user approves
      |
      v
[ Pipeline ] --> ingestion (YouTube comments, App Store reviews)
      |          --> per-source extraction (idea-blinded)
      |          --> preprocessing (PII redaction)
      |          --> synthesis (cross-competitor gaps + quote grounding)
      v
[ Supabase / Postgres ] --> GET /runs/:id
```

**Run lifecycle:** `pending → preflight_ready → running → done | failed`

| Layer | What lives there |
|---|---|
| [`app/api/`](app/api/) | FastAPI routers — one per resource, calls services only |
| [`app/services/`](app/services/) | Orchestration: pre-flight, run pipeline, extraction |
| [`app/ingestion/`](app/ingestion/) | YouTube comment + App Store review fetching |
| [`app/preprocessing/`](app/preprocessing/) | PII redaction (regex + NER) at the persist boundary |
| [`app/llm/`](app/llm/) | Prompting, stage→model routing, JSON response validation |
| [`app/schemas/`](app/schemas/) | Pydantic models for every external boundary |
| [`frontend/src/`](frontend/src/) | React 19 + Vite SPA (feed, new run, run result) |

---

## Tech Stack

| Layer | Technology |
|---|---|---|
| Frontend | React 19, Vite, React Router 7 |
| Backend | Python 3.x, FastAPI, Pydantic 2 |
| LLM | OpenAI `gpt-4o` (per-stage routing) |
| Data | Supabase (Postgres) |
| Sources | YouTube Data API v3, iTunes RSS |
| Testing | pytest, pytest-mock, httpx TestClient |



---

## Getting Started

There is no shared or hosted API key — running the pipeline means bringing your
own. Supabase and the YouTube Data API both have free tiers that comfortably
cover local use; OpenAI is pay-as-you-go, and a run costs cents rather than
dollars.

### Prerequisites

- Python [3.X]+ and Node [20]+
- API keys: OpenAI, YouTube Data API v3
- A Supabase project (Postgres)

### Setup

```bash
git clone https://github.com/jdavi977/Trend-Insight-Engine.git
cd Trend-Insight-Engine

# Backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# Frontend
cd frontend && npm install && cd ..

# Secrets
cp .env.example .env   # then fill in the keys below
```

`.env`:

| Variable | Purpose |
|---|---|
| `OPENAI_KEY` | OpenAI API key |
| `YOUTUBE_API` | YouTube Data API v3 key |
| `SUPABASE_URL` | Supabase project URL |
| `SUPABASE_SERVICE_ROLE_KEY` | Supabase service role key |

### Run

```bash
uvicorn app.main:app --reload      # API  → http://localhost:8000
cd frontend && npm run dev         # SPA  → http://localhost:5173
```

### Test

```bash
pytest                             # backend
cd frontend && npm run lint        # frontend
```

### Running the pipeline locally

`DEMO_READ_ONLY` in [`app/config/settings.py`](app/config/settings.py) ships as
`True`, so a fresh checkout — like the public deploy — serves completed runs and
refuses new ones. Set it to `False` to run the pipeline on your own keys:

```python
DEMO_READ_ONLY = False   # local only — don't commit this
```

The committed value is what deploys, which is why the safe one is committed.

Flipping the flag is a *local* move, and it depends on having the full
dependency set. The public deploy installs
[`requirements-deploy.txt`](requirements-deploy.txt) — a subset that drops the
spaCy stack (`spacy`, `thinc`, `blis`, `numpy`, `en_core_web_sm`, ~250MB) to fit
a free-tier build. Nothing on the read-only path touches it: `import spacy` is
lazy inside `_nlp()` ([`app/preprocessing/redact.py`](app/preprocessing/redact.py)),
and `redact()` is only reached from the pipeline, which the 403 gate blocks.

**So a read-only image cannot run the pipeline even if you flip the flag on it** —
`redact()` raises `ModuleNotFoundError: No module named 'spacy'` at the persist
boundary. That is deliberate: the demo box has no way to spend the author's keys,
by dependency as well as by flag. Local development installs
`requirements.txt`, which has the whole stack.

The flag also decides which secrets the instance must hold. `OPENAI_KEY` and
`YOUTUBE_API` are resolved by their clients at first use, not at import, so a
read-only instance boots with neither one set — that is how the public deploy
carries no spending credential at all rather than a placeholder. Flip the flag
to `False` and `create_app()` requires both at startup, so a missing or typo'd
key fails immediately instead of halfway through a pre-flight.

The frontend reads that state from `GET /` and OR-s it with its own build-time
`VITE_READ_ONLY` (see [`frontend/.env.example`](frontend/.env.example)). The
build flag is what lets the site header and the home hero render the right call
to action on first paint instead of flashing a button that will never work; the
backend flag is what actually decides, so the UI can never offer a run the API
would refuse — and a deploy that forgets `VITE_READ_ONLY` still gates the submit
once the health check answers.

Read-only doesn't hide the run flow. New Run keeps its form and pre-flight
review on screen behind a note explaining why the pipeline is off, because the
review step is part of what the project is showing.

---

## API

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/runs` | Submit an idea; runs pre-flight, returns candidate competitors |
| `POST` | `/runs/:id/approve` | Confirm competitors and start the full pipeline |
| `GET` | `/runs/:id` | Run state, and full results once `done` |
| `GET` | `/runs` | Paginated feed of completed runs |

---


## Roadmap

1. Add more data sources
2. Keep testing and optimizing pipeline