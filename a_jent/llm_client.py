"""Client for local Transformers/Ollama or hosted OpenAI-compatible inference.

The client never logs credentials or provider response bodies.
"""
from __future__ import annotations

import os
import threading
from urllib.parse import urlsplit

import requests


class LLMError(RuntimeError):
    """Safe, user-displayable inference failure."""


class LlamaClient:
    def __init__(self):
        self.provider = os.getenv("LLM_PROVIDER", "openai-compatible").strip().lower()
        self.base_url = os.getenv("LLAMA_API_BASE_URL", "").strip().rstrip("/")
        self.api_key = os.getenv("LLAMA_API_KEY", "").strip()
        if self.provider == "transformers":
            self.model = os.getenv(
                "LLM_TRANSFORMERS_MODEL", "Qwen/Qwen3-0.6B"
            ).strip()
        else:
            self.model = os.getenv("LLAMA_MODEL", "llama-3.3-70b-versatile").strip()
        try:
            self.timeout = float(os.getenv("LLAMA_TIMEOUT_SECONDS", "45"))
        except (TypeError, ValueError):
            self.timeout = 45.0
        self._pipeline = None
        self._pipeline_lock = threading.Lock()

    @property
    def configured(self):
        if self.provider == "transformers":
            return bool(self.model)
        if self.provider != "openai-compatible":
            return False
        return bool(self.base_url and self.api_key and self.model)

    def _get_transformers_pipeline(self):
        if self._pipeline is not None:
            return self._pipeline
        with self._pipeline_lock:
            if self._pipeline is not None:
                return self._pipeline
            try:
                from transformers import pipeline
            except ImportError as exc:
                raise LLMError(
                    'Local Transformers support is not installed. Run '
                    'uv pip install "transformers[torch]" or install '
                    "requirements-architecture.txt."
                ) from exc
            try:
                self._pipeline = pipeline(
                    task="text-generation",
                    model=self.model,
                )
            except Exception as exc:
                raise LLMError(
                    f"Could not load Transformers model {self.model!r} "
                    f"({type(exc).__name__}). Check model access, network "
                    "connectivity, and available memory."
                ) from exc
        return self._pipeline

    @staticmethod
    def _transformers_content(output):
        try:
            generated = output[0]["generated_text"]
        except (TypeError, KeyError, IndexError):
            raise LLMError("Transformers response did not contain generated text.")

        if isinstance(generated, str):
            content = generated
        elif isinstance(generated, list):
            assistant_messages = [
                message for message in generated
                if isinstance(message, dict) and message.get("role") == "assistant"
            ]
            content = assistant_messages[-1].get("content") if assistant_messages else None
        else:
            content = None

        if not isinstance(content, str) or not content.strip():
            raise LLMError("Transformers response did not contain an assistant answer.")
        return content.strip()

    def _endpoint(self) -> str:
        if not self.configured:
            raise LLMError(
                "AI provider is not configured. Set LLM_PROVIDER to "
                "'transformers' for local inference, or configure "
                "LLAMA_API_BASE_URL, LLAMA_API_KEY, and LLAMA_MODEL."
            )
        parsed = urlsplit(self.base_url)
        if parsed.scheme not in {"https", "http"} or not parsed.netloc:
            raise LLMError("LLAMA_API_BASE_URL must be a valid HTTP(S) URL.")
        if parsed.scheme != "https" and parsed.hostname not in {"localhost", "127.0.0.1", "::1"}:
            raise LLMError("Remote AI endpoints must use HTTPS.")
        if self.base_url.endswith("/chat/completions"):
            return self.base_url
        return self.base_url + "/chat/completions"

    def _uses_local_ollama(self) -> bool:
        parsed = urlsplit(self.base_url)
        try:
            return (
                parsed.hostname in {"localhost", "127.0.0.1", "::1"}
                and parsed.port == 11434
            )
        except ValueError:
            return False

    def chat(self, messages, *, temperature=0.2, max_tokens=900):
        if not isinstance(messages, list) or not messages:
            raise LLMError("At least one chat message is required.")
        if not all(
            isinstance(item, dict)
            and item.get("role") in {"system", "user", "assistant"}
            and isinstance(item.get("content"), str)
            for item in messages
        ):
            raise LLMError("Chat messages must contain valid roles and text content.")
        if not 0 <= float(temperature) <= 2:
            raise LLMError("temperature must be between 0 and 2.")
        if not 1 <= int(max_tokens) <= 8192:
            raise LLMError("max_tokens must be between 1 and 8192.")

        if self.provider == "transformers":
            local_pipeline = self._get_transformers_pipeline()
            generation_options = {
                "max_new_tokens": int(max_tokens),
                "tokenizer_encode_kwargs": {"enable_thinking": False},
                "do_sample": float(temperature) > 0,
            }
            if float(temperature) > 0:
                generation_options["temperature"] = float(temperature)
            try:
                with self._pipeline_lock:
                    output = local_pipeline(messages, **generation_options)
            except Exception as exc:
                raise LLMError(
                    f"Transformers inference failed ({type(exc).__name__})."
                ) from exc
            return self._transformers_content(output)

        endpoint = self._endpoint()
        timeout = min(max(self.timeout, 1.0), 120.0)
        use_ollama = self._uses_local_ollama()
        if use_ollama:
            parsed = urlsplit(self.base_url)
            endpoint = f"{parsed.scheme}://{parsed.netloc}/api/chat"
            request_body = {
                "model": self.model,
                "messages": messages,
                "stream": False,
                "think": False,
                "options": {
                    "temperature": float(temperature),
                    "num_predict": int(max_tokens),
                },
            }
        else:
            request_body = {
                "model": self.model,
                "messages": messages,
                "temperature": float(temperature),
                "max_tokens": int(max_tokens),
            }

        try:
            response = requests.post(
                endpoint,
                headers={
                    "Authorization": "Bearer " + self.api_key,
                    "Content-Type": "application/json",
                },
                json=request_body,
                timeout=timeout,
            )
            response.raise_for_status()
            payload = response.json()
        except requests.Timeout as exc:
            raise LLMError("AI provider timed out. Retry the request.") from exc
        except requests.HTTPError as exc:
            status = exc.response.status_code if exc.response is not None else "unknown"
            if status == 429:
                raise LLMError(
                    "AI provider rate-limited the request (HTTP 429). Wait and retry, "
                    "or choose another model."
                ) from exc
            if (
                status == 403
                and urlsplit(self.base_url).hostname == "generativelanguage.googleapis.com"
                and exc.response is not None
            ):
                try:
                    error_payload = exc.response.json()
                except ValueError:
                    error_payload = None
                candidates = error_payload if isinstance(error_payload, list) else [error_payload]
                provider_message = ""
                for item in candidates:
                    if not isinstance(item, dict) or not isinstance(item.get("error"), dict):
                        continue
                    message = item["error"].get("message")
                    if isinstance(message, str):
                        provider_message = message.lower()
                        break
                if "free tier is not available for this project" in provider_message:
                    raise LLMError(
                        "Gemini's free tier is unavailable for this Google project. "
                        "Enable billing in Google AI Studio, then retry."
                    ) from exc
                raise LLMError(
                    "Gemini API access was denied (HTTP 403). Check project billing "
                    "and API-key restrictions."
                ) from exc
            raise LLMError(f"AI provider rejected the request (HTTP {status}).") from exc
        except requests.RequestException as exc:
            raise LLMError("Could not connect to the AI provider.") from exc
        except ValueError as exc:
            raise LLMError("AI provider returned invalid JSON.") from exc

        if use_ollama:
            try:
                content = payload["message"]["content"]
            except (TypeError, KeyError):
                raise LLMError("AI provider response did not contain a chat completion.")
        else:
            try:
                content = payload["choices"][0]["message"]["content"]
            except (TypeError, KeyError, IndexError):
                raise LLMError("AI provider response did not contain a chat completion.")
        if not isinstance(content, str) or not content.strip():
            raise LLMError("AI provider returned an empty response.")
        return content.strip()
