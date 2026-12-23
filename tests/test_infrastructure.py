"""Tests for optional infrastructure fallbacks and local vectorization."""
from a_jent import infrastructure


def test_optional_adapters_fall_back_without_provider_configuration(monkeypatch, tmp_path):
    for name in (
        "REDIS_URL", "S3_BUCKET", "S3_ENDPOINT_URL", "CHROMA_HOST",
        "CHROMA_PORT", "CHROMA_PERSIST_DIR", "CELERY_BROKER_URL",
        "CELERY_RESULT_BACKEND",
    ):
        monkeypatch.delenv(name, raising=False)

    assert infrastructure.cache_get("missing") is None
    assert infrastructure.cache_set("key", {"ok": True}) is False
    assert infrastructure.acquire_lock("lock", "token") is True
    assert infrastructure.lock_exists("lock") is False
    assert infrastructure.upload_object(str(tmp_path / "missing"), "key") is None
    assert infrastructure.index_user_documents("user-1", ["python"], ["resume:1"]) is False
    assert infrastructure.query_user_documents("user-1", "python") == []


def test_semantic_vectors_are_normalized_and_cached(monkeypatch):
    import sys
    from types import SimpleNamespace

    class FakeModel:
        def __init__(self, name):
            self.name = name
            self.calls = 0

        def encode(self, texts, **kwargs):
            self.calls += 1
            assert kwargs["normalize_embeddings"] is True
            assert kwargs["convert_to_numpy"] is True
            return __import__("numpy").array([[0.6, 0.8] for _ in texts])

    instances = []
    def factory(name):
        model = FakeModel(name)
        instances.append(model)
        return model

    monkeypatch.setitem(
        sys.modules, "sentence_transformers",
        SimpleNamespace(SentenceTransformer=factory),
    )
    monkeypatch.setenv("EMBEDDING_PROVIDER", "sentence-transformers")
    monkeypatch.setenv("EMBEDDING_MODEL", "test/model-v1")
    monkeypatch.setattr(infrastructure, "_embedding_model", None)
    monkeypatch.setattr(infrastructure, "_embedding_model_name", None)

    first = infrastructure._vectorize(["python data engineering"])
    second = infrastructure._vectorize(["semantic search"])
    assert first == [[0.6, 0.8]]
    assert second == [[0.6, 0.8]]
    assert len(instances) == 1
    assert instances[0].calls == 2


def test_hashing_embedding_requires_explicit_opt_in(monkeypatch):
    monkeypatch.setenv("EMBEDDING_PROVIDER", "hashing")
    vectors = infrastructure._vectorize(["python data engineering"])
    assert len(vectors) == 1
    assert len(vectors[0]) == 384
    assert abs(sum(value * value for value in vectors[0]) - 1.0) < 1e-6


def test_semantic_embedding_failure_is_not_silently_downgraded(monkeypatch):
    import sys
    from types import SimpleNamespace

    class BrokenModel:
        def __init__(self, name):
            pass
        def encode(self, *args, **kwargs):
            raise OSError("model unavailable")

    monkeypatch.setitem(
        sys.modules, "sentence_transformers",
        SimpleNamespace(SentenceTransformer=BrokenModel),
    )
    monkeypatch.setenv("EMBEDDING_PROVIDER", "sentence-transformers")
    monkeypatch.setenv("EMBEDDING_MODEL", "test/broken")
    monkeypatch.setattr(infrastructure, "_embedding_model", None)
    monkeypatch.setattr(infrastructure, "_embedding_model_name", None)

    try:
        infrastructure._vectorize(["python"])
    except RuntimeError as exc:
        assert str(exc) == "semantic_embedding_generation_failed"
    else:
        raise AssertionError("semantic failures must not silently use hashing")




def test_delete_object_rejects_bucket_mismatch_before_client_creation(monkeypatch):
    monkeypatch.setenv("S3_BUCKET", "owned-bucket")
    try:
        infrastructure.delete_object("s3://other-bucket/users/u/resumes/r/file.pdf")
    except ValueError as exc:
        assert str(exc) == "object_storage_bucket_mismatch"
    else:
        raise AssertionError("bucket mismatch must be rejected")


def test_delete_object_requires_configured_bucket(monkeypatch):
    monkeypatch.delenv("S3_BUCKET", raising=False)
    try:
        infrastructure.delete_object("s3://bucket/users/u/resumes/r/file.pdf")
    except RuntimeError as exc:
        assert str(exc) == "object_storage_not_configured"
    else:
        raise AssertionError("missing bucket configuration must be rejected")


def test_delete_user_documents_is_safe_when_chroma_is_disabled(monkeypatch):
    monkeypatch.delenv("CHROMA_HOST", raising=False)
    monkeypatch.delenv("CHROMA_PERSIST_DIR", raising=False)
    assert infrastructure.delete_user_documents("user-1", ["resume-skills:res-1"]) is True


def test_delete_object_uses_configured_bucket_and_exact_key(monkeypatch):
    from types import SimpleNamespace
    calls = []
    fake_client = SimpleNamespace(
        delete_object=lambda **kwargs: calls.append(kwargs)
    )
    monkeypatch.setenv("S3_BUCKET", "owned-bucket")
    monkeypatch.setitem(
        __import__("sys").modules,
        "boto3",
        SimpleNamespace(client=lambda *args, **kwargs: fake_client),
    )

    assert infrastructure.delete_object(
        "s3://owned-bucket/users/user-1/resumes/res-1/resume.pdf"
    ) is True
    assert calls == [{
        "Bucket": "owned-bucket",
        "Key": "users/user-1/resumes/res-1/resume.pdf",
    }]


def test_delete_user_documents_scopes_delete_by_user_and_ids(monkeypatch, tmp_path):
    from types import SimpleNamespace
    calls = []
    collection = SimpleNamespace(delete=lambda **kwargs: calls.append(kwargs))
    client = SimpleNamespace(get_or_create_collection=lambda **kwargs: collection)
    monkeypatch.setenv("CHROMA_PERSIST_DIR", str(tmp_path / "chroma"))
    monkeypatch.delenv("CHROMA_HOST", raising=False)
    monkeypatch.setattr(infrastructure, "_chroma_client", lambda: client)

    assert infrastructure.delete_user_documents(
        "user-1", ["resume-skills:res-1"]
    ) is True
    assert calls == [{
        "ids": ["resume-skills:res-1"],
        "where": {"user_id": "user-1"},
    }]


def test_semantic_collection_is_always_versioned(monkeypatch):
    monkeypatch.setenv("CHROMA_COLLECTION", "a_jent_user_context")
    assert infrastructure._chroma_collection_name() == "a_jent_user_context_v2"
    monkeypatch.setenv("CHROMA_COLLECTION", "custom_context_v2")
    assert infrastructure._chroma_collection_name() == "custom_context_v2"



def test_upstash_rest_cache_fallback(monkeypatch):
    import json
    import sys
    from types import SimpleNamespace

    monkeypatch.delenv("REDIS_URL", raising=False)
    monkeypatch.setenv("UPSTASH_REDIS_REST_URL", "https://example.upstash.io")
    monkeypatch.setenv("UPSTASH_REDIS_REST_TOKEN", "test-token")
    calls = []

    class FakeResponse:
        def __init__(self, result):
            self.result = result
        def raise_for_status(self):
            return None
        def json(self):
            return {"result": self.result}

    def post(url, **kwargs):
        calls.append((url, kwargs))
        command = kwargs["json"]
        if command[0] == "SET":
            return FakeResponse("OK")
        if command[0] == "GET":
            return FakeResponse(json.dumps({"cached": True}))
        if command[0] == "PING":
            return FakeResponse("PONG")
        raise AssertionError("unexpected Redis REST command")

    monkeypatch.setitem(sys.modules, "requests", SimpleNamespace(post=post))
    assert infrastructure.cache_set("cache:key", {"cached": True}, ttl_seconds=45)
    assert infrastructure.cache_get("cache:key") == {"cached": True}
    assert infrastructure._upstash_rest_command("PING") == "PONG"
    assert calls[0][1]["json"] == ["SET", "cache:key", '{"cached": true}', "EX", 45]
    assert calls[0][1]["headers"]["Authorization"] == "Bearer test-token"


def test_upstash_rest_is_not_used_for_distributed_locks(monkeypatch):
    monkeypatch.delenv("REDIS_URL", raising=False)
    monkeypatch.setenv("UPSTASH_REDIS_REST_URL", "https://example.upstash.io")
    monkeypatch.setenv("UPSTASH_REDIS_REST_TOKEN", "test-token")
    # REST credentials enable cache operations, but do not masquerade as a
    # Redis-protocol broker/lock connection.
    assert infrastructure.acquire_lock("test-lock", "token") is True
