"""Optional production adapters used by the Flask app and Celery workers.

All providers are lazy-loaded. Local JSON/files remain the fallback when a
provider URL/bucket/path is not configured. No credentials are stored here.
"""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)


def redis_available() -> bool:
    return _redis_client() is not None


def _redis_client():
    url = os.getenv("REDIS_URL")
    if not url:
        return None
    try:
        import redis
        client = redis.Redis.from_url(url, decode_responses=True, socket_connect_timeout=1)
        client.ping()
        return client
    except Exception as exc:
        log.warning("Redis unavailable: %s", exc)
        return None



def _upstash_rest_command(*command):
    """Execute one Upstash Redis REST command; never log credentials or URLs."""
    url = os.getenv("UPSTASH_REDIS_REST_URL", "").rstrip("/")
    token = os.getenv("UPSTASH_REDIS_REST_TOKEN", "")
    if not url or not token:
        return None
    try:
        import requests
        response = requests.post(
            url,
            headers={"Authorization": f"Bearer {token}"},
            json=list(command),
            timeout=3,
        )
        response.raise_for_status()
        payload = response.json()
        if isinstance(payload, dict) and payload.get("error"):
            raise RuntimeError("upstash_redis_command_failed")
        return payload.get("result") if isinstance(payload, dict) else None
    except Exception as exc:
        log.warning("Upstash REST command failed: %s", type(exc).__name__)
        return None


def cache_get(key: str):
    client = _redis_client()
    if client:
        try:
            value = client.get(key)
            return json.loads(value) if value else None
        except Exception as exc:
            log.warning("Redis cache read failed: %s", type(exc).__name__)
            return None
    value = _upstash_rest_command("GET", key)
    if value is None:
        return None
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return value


def cache_set(key: str, value: Any, ttl_seconds: int = 300) -> bool:
    encoded = json.dumps(value, default=str)
    client = _redis_client()
    if client:
        try:
            client.setex(key, ttl_seconds, encoded)
            return True
        except Exception as exc:
            log.warning("Redis cache write failed: %s", type(exc).__name__)
            return False
    result = _upstash_rest_command("SET", key, encoded, "EX", max(1, int(ttl_seconds)))
    return result == "OK"


def acquire_lock(key: str, token: str, ttl_seconds: int = 3600) -> bool:
    if not os.getenv("REDIS_URL"):
        return True  # local development uses the Flask process-local guard
    client = _redis_client()
    if not client:
        return False  # fail closed when distributed coordination was configured
    try:
        return bool(client.set(key, token, nx=True, ex=ttl_seconds))
    except Exception as exc:
        log.warning("Redis lock unavailable: %s", exc)
        return False


def lock_exists(key: str) -> bool:
    client = _redis_client()
    if not client:
        return False
    try:
        return bool(client.exists(key))
    except Exception as exc:
        log.warning("Redis lock status failed: %s", exc)
        return False


def release_lock(key: str, token: str) -> None:
    client = _redis_client()
    if not client:
        return
    try:
        client.eval(
            "if redis.call('get', KEYS[1]) == ARGV[1] then return redis.call('del', KEYS[1]) else return 0 end",
            1, key, token,
        )
    except Exception as exc:
        log.warning("Redis lock release failed: %s", exc)


def upload_object(file_path: str, key: str, content_type: str | None = None) -> str | None:
    bucket = os.getenv("S3_BUCKET")
    if not bucket:
        return None
    try:
        import boto3
        client = boto3.client(
            "s3",
            endpoint_url=os.getenv("S3_ENDPOINT_URL") or None,
            region_name=os.getenv("AWS_REGION", "us-east-1"),
        )
        extra = {"ContentType": content_type} if content_type else {}
        client.upload_file(file_path, bucket, key, ExtraArgs=extra)
        return f"s3://{bucket}/{key}"
    except Exception as exc:
        log.exception("S3 upload failed for %s: %s", key, exc)
        raise RuntimeError("object_storage_upload_failed") from exc


def download_object(uri: str, destination_path: str) -> str:
    """Restore an S3 object to a local compatibility path."""
    if not uri or not uri.startswith("s3://"):
        raise ValueError("invalid_object_storage_uri")
    bucket_and_key = uri[5:]
    bucket, separator, key = bucket_and_key.partition("/")
    if not separator or not bucket or not key:
        raise ValueError("invalid_object_storage_uri")
    configured_bucket = os.getenv("S3_BUCKET")
    if not configured_bucket or bucket != configured_bucket:
        raise ValueError("object_storage_bucket_mismatch")
    try:
        import boto3
        destination = Path(destination_path)
        destination.parent.mkdir(parents=True, exist_ok=True)
        boto3.client(
            "s3",
            endpoint_url=os.getenv("S3_ENDPOINT_URL") or None,
            region_name=os.getenv("AWS_REGION", "us-east-1"),
        ).download_file(bucket, key, str(destination))
        return str(destination)
    except Exception as exc:
        log.exception("S3 download failed for %s: %s", uri, exc)
        raise RuntimeError("object_storage_download_failed") from exc


def delete_object(uri: str) -> bool:
    """Delete an object from the configured bucket after validating its URI."""
    if not uri or not uri.startswith("s3://"):
        raise ValueError("invalid_object_storage_uri")
    bucket_and_key = uri[5:]
    bucket, separator, key = bucket_and_key.partition("/")
    configured_bucket = os.getenv("S3_BUCKET")
    if not separator or not bucket or not key:
        raise ValueError("invalid_object_storage_uri")
    if not configured_bucket:
        raise RuntimeError("object_storage_not_configured")
    if bucket != configured_bucket:
        raise ValueError("object_storage_bucket_mismatch")
    try:
        import boto3
        boto3.client(
            "s3",
            endpoint_url=os.getenv("S3_ENDPOINT_URL") or None,
            region_name=os.getenv("AWS_REGION", "us-east-1"),
        ).delete_object(Bucket=bucket, Key=key)
        return True
    except Exception as exc:
        log.exception("S3 object deletion failed")
        raise RuntimeError("object_storage_delete_failed") from exc


def delete_user_documents(user_id: str, ids: list[str]) -> bool:
    """Delete only the specified vector IDs belonging to the authenticated user."""
    if not user_id or not ids:
        return True
    if not (os.getenv("CHROMA_HOST") or os.getenv("CHROMA_PERSIST_DIR")):
        return True
    try:
        client = _chroma_client()
        collection = client.get_or_create_collection(
            name=_chroma_collection_name(),
            metadata={"hnsw:space": "cosine"},
        )
        collection.delete(ids=ids, where={"user_id": user_id})
        return True
    except Exception as exc:
        log.exception("Chroma user-document deletion failed")
        raise RuntimeError("vector_index_delete_failed") from exc


_embedding_model = None
_embedding_model_name = None


def _vectorize(texts: list[str]) -> list[list[float]]:
    """Create normalized semantic embeddings using a pinned local sentence-transformer.

    The embedding model is loaded lazily and cached in each worker process.
    A dedicated v2 Chroma collection prevents mixing legacy hashing vectors
    with semantic vectors. Set EMBEDDING_PROVIDER=hashing only for explicit
    compatibility/testing; production defaults to sentence-transformers.
    """
    if not texts:
        return []
    provider = os.getenv("EMBEDDING_PROVIDER", "sentence-transformers").strip().lower()
    if provider == "hashing":
        from sklearn.feature_extraction.text import HashingVectorizer
        vectorizer = HashingVectorizer(n_features=384, alternate_sign=False, norm="l2")
        return vectorizer.transform(texts).toarray().astype(float).tolist()
    if provider != "sentence-transformers":
        raise ValueError("unsupported_embedding_provider")

    global _embedding_model, _embedding_model_name
    model_name = os.getenv(
        "EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2"
    ).strip()
    if not model_name:
        raise ValueError("embedding_model_not_configured")
    try:
        if _embedding_model is None or _embedding_model_name != model_name:
            from sentence_transformers import SentenceTransformer
            _embedding_model = SentenceTransformer(model_name)
            _embedding_model_name = model_name
        vectors = _embedding_model.encode(
            [str(item or "") for item in texts],
            normalize_embeddings=True,
            convert_to_numpy=True,
            show_progress_bar=False,
        )
        return vectors.astype(float).tolist()
    except Exception as exc:
        log.exception("Semantic embedding generation failed")
        raise RuntimeError("semantic_embedding_generation_failed") from exc


def _chroma_collection_name() -> str:
    """Keep semantic vectors isolated from every legacy collection."""
    configured = os.getenv("CHROMA_COLLECTION", "a_jent_user_context").strip()
    if not configured:
        configured = "a_jent_user_context"
    return configured if configured.endswith("_v2") else configured + "_v2"


def _chroma_client():
    import chromadb
    host = os.getenv("CHROMA_HOST")
    if host:
        return chromadb.HttpClient(
            host=host,
            port=int(os.getenv("CHROMA_PORT", "8000")),
            ssl=str(os.getenv("CHROMA_SSL", "false")).lower() == "true",
        )
    path = os.getenv("CHROMA_PERSIST_DIR")
    return chromadb.PersistentClient(path=path) if path else None


def index_user_documents(user_id: str, documents: list[str], ids: list[str],
                         metadatas: list[dict] | None = None) -> bool:
    if not (os.getenv("CHROMA_HOST") or os.getenv("CHROMA_PERSIST_DIR")) or not documents:
        return False
    try:
        client = _chroma_client()
        collection = client.get_or_create_collection(
            name=_chroma_collection_name(),
            metadata={"hnsw:space": "cosine"},
        )
        clean_meta = []
        for item in (metadatas or [{} for _ in documents]):
            clean_meta.append({k: v for k, v in item.items()
                               if isinstance(v, (str, int, float, bool))})
        collection.upsert(
            ids=ids,
            documents=documents,
            embeddings=_vectorize(documents),
            metadatas=[{"user_id": user_id, **m} for m in clean_meta],
        )
        return True
    except Exception as exc:
        log.exception("Chroma indexing failed: %s", exc)
        raise RuntimeError("vector_index_write_failed") from exc


def query_user_documents(user_id: str, query: str, limit: int = 5) -> list[dict]:
    if not (os.getenv("CHROMA_HOST") or os.getenv("CHROMA_PERSIST_DIR")) or not query.strip():
        return []
    try:
        client = _chroma_client()
        collection = client.get_or_create_collection(
            name=_chroma_collection_name(),
            metadata={"hnsw:space": "cosine"},
        )
        count = collection.count()
        if count == 0:
            return []
        result = collection.query(
            query_embeddings=_vectorize([query]),
            n_results=min(max(1, min(int(limit), 10)), count),
            where={"user_id": user_id},
            include=["documents", "metadatas", "distances"],
        )
        docs = result.get("documents", [[]])[0]
        metas = result.get("metadatas", [[]])[0]
        distances = result.get("distances", [[]])[0]
        return [
            {"document": doc, "metadata": meta or {}, "distance": distances[i]}
            for i, (doc, meta) in enumerate(zip(docs, metas))
        ]
    except Exception as exc:
        log.exception("Chroma query failed: %s", exc)
        return []


def service_health() -> dict:
    status = {"redis": "disabled", "redis_rest": "disabled", "celery": "disabled",
              "chromadb": "disabled", "object_storage": "disabled"}
    if os.getenv("REDIS_URL"):
        status["redis"] = "ready" if _redis_client() else "unavailable"
    if os.getenv("UPSTASH_REDIS_REST_URL") or os.getenv("UPSTASH_REDIS_REST_TOKEN"):
        ping = _upstash_rest_command("PING")
        status["redis_rest"] = "ready" if ping == "PONG" else "unavailable"
    if os.getenv("CELERY_BROKER_URL") or os.getenv("REDIS_URL"):
        try:
            from celery_app import celery_app
            if celery_app:
                inspector = celery_app.control.inspect(timeout=1)
                status["celery"] = "ready" if inspector.ping() else "unavailable"
            else:
                status["celery"] = "unavailable"
        except Exception:
            status["celery"] = "unavailable"
    if os.getenv("CHROMA_HOST") or os.getenv("CHROMA_PERSIST_DIR"):
        try:
            _chroma_client()
            status["chromadb"] = "ready"
        except Exception:
            status["chromadb"] = "unavailable"
    if os.getenv("S3_BUCKET"):
        try:
            import boto3
            boto3.client("s3", endpoint_url=os.getenv("S3_ENDPOINT_URL") or None,
                         region_name=os.getenv("AWS_REGION", "us-east-1")).head_bucket(
                             Bucket=os.getenv("S3_BUCKET"))
            status["object_storage"] = "ready"
        except Exception:
            status["object_storage"] = "unavailable"
    return status
