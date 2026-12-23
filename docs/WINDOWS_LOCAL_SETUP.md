# Windows local development (no Docker, no WSL terminal)

This guide runs A-JENT directly on Windows. Docker is not required.

## 1. Create a virtual environment

Open PowerShell in the cloned repository:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

If activation is blocked in the current PowerShell process:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

Install optional integrations only if you intend to use them:

```powershell
pip install -r requirements-architecture.txt
```

## 2. Configure local mode

```powershell
Copy-Item .env.example .env
```

For a basic local run:
- Do not set `REDIS_URL`, `CELERY_BROKER_URL`, or `CELERY_RESULT_BACKEND`.
- Keep `CELERY_ENABLED=false`.
- Do not set `S3_BUCKET` unless an S3-compatible service is configured.
- MongoDB is optional for development because the application includes JSON fallback storage.
- For embedded ChromaDB, install optional requirements and set `CHROMA_PERSIST_DIR=./data/chroma`; leave it blank to disable vector storage.
- For local inference, run Ollama and configure `LLAMA_API_BASE_URL=http://127.0.0.1:11434/v1`, `LLAMA_API_KEY=ollama`, `LLAMA_MODEL=gemma4:12b`, and `LLAMA_TIMEOUT_SECONDS=120` (or another model installed in Ollama). Hosted OpenAI-compatible providers are optional: Gemini uses `https://generativelanguage.googleapis.com/v1beta/openai`; OpenRouter uses `https://openrouter.ai/api/v1`; Cloudflare Workers AI uses `https://api.cloudflare.com/client/v4/accounts/<ACCOUNT_ID>/ai/v1` and a token with Workers AI Read and Edit permissions.
- To use local Hugging Face Transformers inference instead, install `uv pip install "transformers[torch]"` (or `pip install "transformers[torch]"`) and set `LLM_PROVIDER=transformers`. The default model is `Qwen/Qwen3-0.6B`; override it with `LLM_TRANSFORMERS_MODEL`. The model is downloaded and cached on first use, and inference runs locally.

Do not commit `.env`, resume files, or runtime user data.

## 3. Run the application

```powershell
python dashboard/app.py
```

Open the local URL printed by Flask. The dashboard's documented default is port 8765; confirm the actual startup message.

## 4. Run a one-time job search

```powershell
python job_search_agent.py --once
```

## 5. Run tests

```powershell
pip install pytest
pytest -q
```

## 6. Enable infrastructure later

Only enable Redis/Celery after Redis is installed and reachable. Only enable S3 after bucket and credentials are configured. Embedded ChromaDB is suitable for a single local process; use a shared Chroma server for multi-process deployments.

A successful Flask startup is not proof that every integration is operational. Check the application's AI health endpoint and run the relevant integration tests before deployment.
