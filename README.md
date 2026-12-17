# MeetingMind

An AI meeting assistant: upload a meeting recording (or paste a transcript) and get back a transcript, a summary, **action items with owners and deadlines**, and the **decisions** that were made. Action items can be ticked off as they get done.

Built end to end as a portfolio project: React frontend, Python backend, background workers, Postgres, Docker Compose, and a focus on resilience when external APIs fail. It runs completely **free of charge** (open-source tools and a free LLM tier).


## Features

- Upload an audio or video recording, or paste a transcript
- Speech-to-text with Whisper (runs locally, no API fees)
- LLM-generated summary, action items (task, owner, due) and decisions
- Checkable action items, stored as database rows so they can be queried across meetings
- Background processing with live status: `processing`, `transcribed`, `done`, `failed`
- Transcript stays visible if the summary fails, with a **Retry summary** button
- Responsive layout (Tailwind: grid, flexbox, breakpoints, transitions)
- One command to run the whole system

## Architecture

```mermaid
flowchart LR
    Browser["Browser<br/>React + Tailwind"] --> Nginx["Nginx<br/>static files + /api proxy"]
    Nginx --> API["Meeting API<br/>FastAPI"]
    API --> PG[("Postgres")]
    API --> Redis[("Redis queue")]
    API --> Files[("Uploads volume")]
    Redis --> T["Transcriber worker<br/>Whisper"]
    Redis --> S["Summarizer worker<br/>LLM calls"]
    T --> Files
    T --> PG
    S --> PG
    S --> LLM["LLM API<br/>Gemini or Claude"]
```

**How a recording is processed**

1. The browser uploads the file to `POST /api/meetings`. The API stores the file, creates a meeting with status `processing`, queues a transcription job and immediately returns `202`.
2. The **transcriber** worker converts audio to text, saves the transcript (status `transcribed`) and queues a summary job.
3. The **summarizer** worker asks the LLM for a structured summary, validates it, and saves the summary, action items and decisions (status `done`).
4. The browser polls the API while a meeting is in progress.

Workers are separate containers built from the same image, so they can be scaled independently: `docker compose up -d --scale summarizer=3`.

## Tech stack

| Area | Used now | Planned |
|---|---|---|
| Frontend | React, Vite, Tailwind CSS | Deployed static build |
| Backend | Python, FastAPI, SQLAlchemy, Pydantic | |
| Async jobs | Celery, Redis | |
| AI | faster-whisper (speech-to-text), Gemini or Claude (summaries) | |
| Database | Postgres 16 | |
| Packaging | uv (lockfile), Docker, Docker Compose | Kubernetes (k3s) |
| Edge | Nginx (static files, `/api` reverse proxy) | Rate limiting, HTTPS |
| Resilience | Timeouts, retries with backoff, model fallback, durable queue | Circuit breaker, rate limiting |
| Observability | Container logs | Prometheus, Grafana, request-ID tracing |
| CI/CD | | Jenkins pipeline |

## Getting started

### Prerequisites

- Docker with the Compose plugin
- An LLM API key. A free Gemini key from [Google AI Studio](https://aistudio.google.com/apikey) is enough.

### Run it

```bash
git clone https://github.com/richatech/meetingmind.git
cd meetingmind

cp backend/.env.example backend/.env
# edit backend/.env: add your API key and a model name (see Configuration)

docker compose up --build
```

Open **http://localhost:8080**. API docs (Swagger UI) are at http://localhost:8000/docs.

The first transcription downloads the Whisper model (about 150 MB) into a Docker volume, so it takes a few minutes once.

Handy commands:

| Task | Command |
|---|---|
| Start in the background | `docker compose up -d` |
| Stop, keep your data | `docker compose down` |
| Rebuild after changing code | `docker compose up -d --build` |
| Watch worker logs | `docker compose logs -f transcriber summarizer` |

### Development mode (faster feedback)

Run only the infrastructure in Docker and the app on your machine. Do not run this and the full stack at the same time, because both use the same ports.

```bash
docker compose up -d db redis

cd backend
uv sync
uv run uvicorn app.main:app --reload                                            # terminal 1
uv run celery -A app.celery_app worker -Q transcription,summary -c 1 --loglevel=info   # terminal 2

cd frontend
npm install
npm run dev                                                                     # terminal 3
```

## Configuration

Set these in `backend/.env` (never commit this file).

| Variable | Meaning |
|---|---|
| `LLM_PROVIDER` | `gemini` or `anthropic` |
| `GEMINI_API_KEY` | Key from Google AI Studio |
| `GEMINI_MODEL` | One or more model names, comma-separated, tried in order (fallback) |
| `ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL` | Only when `LLM_PROVIDER=anthropic` |
| `LLM_TIMEOUT_SECONDS` | Timeout for each LLM call (default 90) |

Model names change over time. To list the models your key can use:

```bash
cd backend
uv run python -c "
from dotenv import load_dotenv; import os
load_dotenv()
from google import genai
c = genai.Client(api_key=os.getenv('GEMINI_API_KEY'))
for m in c.models.list():
    if 'generateContent' in (m.supported_actions or []):
        print(m.name)
"
```

Use a name containing `flash`, without the `models/` prefix.

## API

Through Nginx the API is available under `/api` (for example `http://localhost:8080/api/meetings`).

| Method and path | Purpose |
|---|---|
| `POST /meetings` | Upload audio or video (multipart form). Returns `202` |
| `POST /meetings/text` | Create from a pasted transcript. Returns `202` |
| `GET /meetings` | List meetings, newest first |
| `GET /meetings/{id}` | Meeting detail with summary, action items, decisions |
| `POST /meetings/{id}/retry` | Re-run the summary from the saved transcript |
| `PATCH /action-items/{id}` | Mark an action item done or not done |
| `GET /health` | Health check |

## Resilience

External APIs fail, and the free tiers fail often. While building this I hit 503 (model overloaded), 404 (wrong model name), 504 (deadline exceeded) and malformed LLM output. The app handles them like this:

- **Timeouts** on every LLM call, so a stalled request fails instead of hanging.
- **Retries with exponential backoff** for transient errors (429, 5xx, network). Permanent errors such as a bad key or model name fail fast instead of retrying.
- **Model fallback:** `GEMINI_MODEL` accepts several models, tried in order.
- **Output validation:** the LLM response is parsed and validated with Pydantic, and the model is asked for a JSON schema.
- **Durable queue:** jobs live in Redis, so restarting the API does not lose running or waiting work.
- **Graceful degradation:** if summarising fails, the transcript is still shown and the summary can be retried with one click.
- **Queue outage handling:** if Redis is unreachable, the API returns `503` and marks the meeting as failed instead of leaving it stuck.

Next: a circuit breaker so repeated LLM failures stop hitting the provider, and rate limiting at the edge.

## Design decisions

- **Separate tables for action items and decisions** instead of one JSON blob, so it is possible to query across meetings (for example, all open items for one person).
- **`202 Accepted` plus polling** for long-running work. Simple and reliable; Server-Sent Events could replace polling later.
- **Celery and Redis instead of in-process background tasks**, so jobs survive API restarts and workers scale separately.
- **Nginx as the gateway** instead of a managed API gateway, which keeps the project free and shows reverse-proxy configuration.
- **Compose DNS (and later Kubernetes Services) for service discovery**, so a registry such as Eureka is not needed for this Python stack.
- **A provider switch** for the LLM, so the app is not tied to one vendor or to a paid plan.

## Project structure

```
meetingmind/
├── backend/
│   ├── app/
│   │   ├── main.py          # FastAPI routes
│   │   ├── celery_app.py    # Celery config and queues
│   │   ├── tasks.py         # transcribe and summarize jobs
│   │   ├── transcribe.py    # faster-whisper wrapper
│   │   ├── summarize.py     # LLM providers, retries, fallback, validation
│   │   ├── models.py        # SQLAlchemy tables
│   │   ├── schemas.py       # Pydantic schemas
│   │   └── db.py            # database engine and sessions
│   ├── Dockerfile
│   ├── pyproject.toml
│   ├── uv.lock
│   └── .env.example
├── frontend/                # React + Vite + Tailwind, served by Nginx
│   ├── src/App.jsx
│   ├── nginx.conf
│   └── Dockerfile
├── docker-compose.yml
└── docs/                    # screenshots and diagrams
```

## Roadmap

- [x] Upload, transcription, LLM summary, action items and decisions
- [x] Postgres with a proper schema
- [x] Docker Compose: whole system with one command
- [x] Celery and Redis job queue with separate workers
- [x] Timeouts, retries, model fallback, retry button
- [ ] Circuit breaker and "summary pending" state
- [ ] Rate limiting (Nginx and API)
- [ ] Prometheus metrics and a Grafana dashboard
- [ ] Dashboard views: all action items, stats, search
- [ ] CI/CD pipeline with Jenkins
- [ ] Automated tests
- [ ] Kubernetes (k3s) manifests
- [ ] Optional cloud deployment

## Running at zero cost

Everything here is open source or has a free tier, and each paid service has a free stand-in:

| Paid option | Free alternative used or planned |
|---|---|
| Hosted LLM API | Gemini free tier, or a local model |
| Managed Postgres, Redis | Containers in Compose |
| S3 object storage | Docker volume now, MinIO (S3-compatible) later |
| Managed Kubernetes | k3s or kind on a laptop |
| Cloud monitoring | Prometheus and Grafana |
| Cloud VM | A local Ubuntu VM for deployment rehearsal |

## Troubleshooting

| Problem | Cause and fix |
|---|---|
| `address already in use` on port 8000 or 8080 | Another process or an older stack is using the port. Stop it, or run `docker compose down` first |
| `404 NOT_FOUND ... models/...` | `GEMINI_MODEL` is wrong or still a placeholder. List models with the command above |
| `API key not valid` | `GEMINI_API_KEY` is missing or still a placeholder. Restart the containers after editing `.env` |
| `open() got an unexpected keyword argument 'metadata_errors'` | `av` is too new for faster-whisper. The project pins `av<17` |
| A meeting shows `failed` | Open it to read the error; use **Retry summary** if the transcript exists |
| Config change has no effect | Recreate the containers: `docker compose up -d --force-recreate` |

## Notes

Meeting recordings can be sensitive. Use synthetic or sample meetings for demos, and remember that free LLM tiers may use submitted content to improve their products.

## License

MIT