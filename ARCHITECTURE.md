# A-JENT Six-Layer Hybrid Architecture

This document describes the architecture as implemented and distinguishes
active workflows from optional deployment components.

## Six-layer design

| Layer | Components | Implementation and interface |
|---|---|---|
| 1. Presentation | Flask dashboard, AI chat, preferences | dashboard/; dashboard/ai-chat.js calls the AI API and renders a confirmation action for discovery. |
| 2. Application | Flask API, session identity, CSRF, validation | dashboard/app.py registers a_jent.architecture_api; state-changing routes use Flask-WTF CSRF and session identity. |
| 3. Hybrid Agent Intelligence | Llama 3.3, task planner, agent router | a_jent/agent_runtime.py routes requests. /api/ai/chat receives bounded user-scoped summaries; Llama explains and plans but does not calculate scores or perform side effects. |
| 4. Domain Services | Job sources, resume parser, matching, filtering, normalization, deduplication, notifications | Confirmed discovery delegates to the existing /api/start-search implementation and job_search_agent.run_search_for_user, which owns source fetching, resume-based scoring, persistence, and configured notifications. |
| 5. Data | User resumes/profiles, seen/saved/applied jobs, MongoDB/JSON | db.py is the persistence boundary. The AI context builder reads only the signed-in user's profile and seen-job records and forwards a limited summary, never credentials or the full user document. |
| 6. Infrastructure | Flask runtime, optional local Transformers/Ollama or hosted model, workers/adapters | a_jent/llm_client.py supports lazy local Transformers inference and configured OpenAI-compatible endpoints. Thread-based background search is the current dashboard execution path; Celery, Redis, ChromaDB, and S3 remain optional and are not required by this workflow. |

## Integrated request workflows

### A. AI-assisted job discovery

1. The user submits a natural-language request in the dashboard chat.
2. TaskPlanner classifies it as discovery. The chat response remains advisory and does not start work.
3. The dashboard displays a confirmation action. No discovery side effect occurs until the user clicks it.
4. The browser sends POST /api/ai/discover with { "confirm": true } and the session CSRF token.
5. The endpoint validates the session and confirmation, then delegates to the existing authenticated /api/start-search view.
6. /api/start-search verifies that the user has a primary resume, enforces one active search per user, and uses its existing synchronous or background execution setting.
7. job_search_agent.run_search_for_user executes the existing domain pipeline. Job acquisition, normalization, hybrid ranking, deduplication, persistence, and configured notification delivery remain Python-owned. The shared score combines 80% explainable profile matching with 20% TF-IDF similarity; hard constraint failures remain incompatible. The initial weights are heuristic, not calibrated probabilities. The interactive dashboard path explicitly disables automatic applications.
8. The dashboard reports whether a search is running, queued, completed, or failed; /api/search-status returns a safe failure code when a configured source or worker fails.

### B. Context-aware AI chat

1. The authenticated /api/ai/chat route obtains the user ID only from the Flask session.
2. _build_agent_context reads that user's primary resume summary, profile preferences, and up to five highest-scoring seen jobs.
3. Only the allowlisted resume_summary, profile_summary, jobs, and match_results fields are sent to AgentRouter; raw resume text, passwords, tokens, session IDs, and arbitrary user fields are excluded.
4. The configured model (hosted, Ollama, or local Transformers) generates explanations from supplied evidence. Python remains authoritative for numeric scores and workflow execution.

## API contracts

### GET /api/ai/health
Returns model configuration, service health, available agents, and the discovery workflow route. Never returns provider credentials.

### POST /api/ai/chat
Requires an authenticated Flask session and valid CSRF token.

Request:
```json
{ "message": "Find entry-level Python jobs" }
```

Returns agent, answer, deterministic plan, llm_configured, and the names of context fields attached. Discovery responses are advisory and require a separate confirmation call.

### POST /api/ai/discover
Requires an authenticated session, valid CSRF token, and explicit confirmation.

Request:
```json
{ "confirm": true }
```

Delegates to the existing search workflow. Configured job-match notifications may be sent; automatic application submission is explicitly disabled for this interactive path. Returns the established start-search response. Errors include 401 authentication_required, 400 confirmation_required, 400 when no usable resume exists, 409 when the user's search is already running, and 503 workflow_unavailable if the search route is not registered.

### GET/PUT /api/ai/preferences
Authenticated. Supported values remain operation_mode=command and autonomy=controlled.

## Infrastructure integration

The optional infrastructure now has concrete runtime adapters in
`a_jent/infrastructure.py` and health is exposed through
`GET /api/ai/health`.

| Provider | Runtime integration | Enablement |
|---|---|---|
| Redis | JSON cache helpers and a per-user distributed search lock (SET NX + expiry; compare-and-delete release). | Set `REDIS_URL`. |
| Celery | `a_jent.run_user_job_search` executes the existing Python search pipeline in a worker; the API queues jobs only when explicitly enabled. | Set `CELERY_ENABLED=true` and `CELERY_BROKER_URL` (or `REDIS_URL`), then run `celery -A celery_app.celery_app worker --loglevel=INFO`. |
| ChromaDB | Persistent per-user vector collection. Resume upload indexes extracted skill summaries with normalized `sentence-transformers/all-MiniLM-L6-v2` embeddings by default; hashing vectors are an explicit compatibility/testing opt-in. Chat retrieves only user-scoped skill-summary documents, never raw resume text. | Set `CHROMA_HOST` and `CHROMA_PORT` for the shared Chroma service (recommended), or `CHROMA_PERSIST_DIR` for single-process embedded mode. |
| S3-compatible storage | Resume upload copies the file to the configured bucket under a user-scoped object key and records its URI in resume metadata. Local file copy remains for existing parser/auto-apply compatibility. | Set `S3_BUCKET`, AWS credentials, and optional `S3_ENDPOINT_URL` (MinIO). |
| MongoDB | Existing `db.py` persistence plus agent conversation storage; included in health output. | Set `MONGODB_URI`. |

Celery is deliberately opt-in: without `CELERY_ENABLED=true`, the current
synchronous/threaded execution path is retained. When Celery is enabled but
unavailable, the API returns 503 rather than silently claiming a task was
queued. When `REDIS_URL` is omitted, the application uses its process-local
guard for single-process development. If Redis is configured but unavailable,
new searches fail closed rather than dropping distributed coordination.

Install the optional packages with `pip install -r requirements-architecture.txt`.
For local service dependencies, start `docker compose -f docker-compose.infrastructure.yml up -d`.
Copy `.env.example` to `.env`, set secrets locally, and never commit that file.
The application process and Celery worker use the same Chroma service endpoint
and collection; the Compose stack persists Chroma data in a named volume.

For hosted inference, set LLAMA_API_BASE_URL, LLAMA_API_KEY, and optionally
LLAMA_MODEL (default llama-3.3-70b-versatile). Local Transformers inference is
opt-in with LLM_PROVIDER=transformers and LLM_TRANSFORMERS_MODEL (default
Qwen/Qwen3-0.6B); install `transformers[torch]` first. Keep hosted credentials
in environment variables or a secret manager, never in source control.

## Safety boundaries

- Command operation mode and controlled autonomy are the supported settings.
- Discovery requires a separate explicit user confirmation.
- Interactive dashboard searches explicitly disable auto-apply, even if the global auto-apply setting is enabled; applying to jobs remains a separate user-controlled workflow.
- Existing session authentication, per-user concurrency guard, resume validation, and CSRF middleware remain authoritative.
- Only allowlisted summaries for the authenticated user are sent to hosted Llama; no raw resume text, credentials, or session identifiers are sent.
- Hybrid explainable/TF-IDF scores and match explanations are calculated by Python, never invented or overwritten by Llama.
- The chat endpoint does not submit applications or modify profile data.
