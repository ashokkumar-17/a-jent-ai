# Production deployment and release gates

This guide is provider-neutral. A-JENT supports local Windows execution
without Docker or WSL; production hosting is a separate deployment decision.
Do not expose Flask's development server to the public internet.

## Deployment shape

- Run Flask with a production WSGI server (Gunicorn on Linux, Waitress on
  Windows) behind a TLS-terminating reverse proxy or managed HTTPS platform.
- Keep web processes stateless. Use MongoDB for durable user/job/payment state
  and shared Redis for rate limits, distributed locks and Celery. Do not use
  JSON fallback files or `memory://` rate limiting with multiple workers.
- Store resumes in private object storage with encryption, access controls,
  retention and deletion policies. Never serve uploads as public static files.
- Run Celery workers separately only after broker connectivity, retries,
  idempotency and monitoring are verified.
- Keep ChromaDB private. When ChromaDB is enabled, the default embedding
  provider is the normalized local
  `sentence-transformers/all-MiniLM-L6-v2` model. The legacy
  HashingVectorizer is available only with explicit
  `EMBEDDING_PROVIDER=hashing` opt-in. Evaluate retrieval quality on a labelled
  dataset before claiming production relevance.

## Required production configuration

Set secrets in the hosting provider's secret manager, never in source control:

- `FLASK_ENV=production` and a high-entropy `SECRET_KEY`.
- `SESSION_COOKIE_SECURE=true`; serve the entire site over HTTPS.
- `RATELIMIT_STORAGE_URI` pointing to shared Redis.
- `MONGODB_URI` pointing to a secured, backed-up database.
- `MONGODB_REQUIRED=true` so startup fails closed if MongoDB is missing or unavailable.
- `LLAMA_API_BASE_URL`, `LLAMA_API_KEY`, and `LLAMA_MODEL` for live hosted
  model inference. Provider must expose OpenAI-compatible Chat Completions.
- Cashfree production credentials only after sandbox webhook signature,
  idempotency, refund and subscription lifecycle tests pass.
- Notification credentials only for channels explicitly enabled by the user.
- Private object-storage settings if resumes are externalized.

Never set `SUBSCRIPTION_REQUIRED=false` in a public production deployment.
Do not set `NUM_PROXIES` unless the trusted proxy hop count is known.

## Release gates (demonstrate; do not assume)

| Workstream | Evidence required before production |
|---|---|
| Authentication/privacy | Multi-account isolation tests against MongoDB; session rotation/expiry/logout; CSRF; secure cookies; shared rate limits; access-control review |
| Resume processing | Real PDF/DOCX fixtures including malformed, scanned, large and multi-column documents; no cross-user file access; deletion/retention test |
| Job discovery | Source contract tests, timeouts, retry/backoff, rate-limit handling, normalized URLs, deduplication and source attribution |
| Llama agents | Live provider smoke test; timeout/error handling; token/cost limits; prompt-injection tests; model has no authority over scores or side effects |
| Matching/retrieval | Labelled resume/job set; precision@k/recall@k and ranking metrics; calibrated thresholds; semantic-vs-lexical ablation |
| Dashboard | Browser E2E for register/login/upload/chat/search/save/application tracking/logout on desktop and mobile |
| Payments/notifications | Cashfree sandbox and signed webhook tests; duplicate webhook idempotency; retries/dead-letter monitoring; opt-in and unsubscribe |
| Operations | HTTPS, secret manager, backup/restore drill, migrations, structured logs, metrics, alerts, dependency scanning and rollback |

## Windows local run (no Docker/WSL)

Use [Windows local setup](WINDOWS_LOCAL_SETUP.md). JSON fallback is for
single-user development only. For production-like tests, connect MongoDB and
Redis explicitly and use isolated test accounts/databases.

## Important limitations

A green unit-test suite is not proof of production readiness. CI cannot verify
real Llama, Cashfree, SMTP/SendGrid, Telegram/Discord, MongoDB, Redis, S3 or
hosting credentials. Mark an integration verified only after a successful
non-production smoke test with credentials held by the deployment owner.
