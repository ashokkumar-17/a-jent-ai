"""Regression tests for per-user JSON persistence isolation."""

import db


def _use_local_user_stores(monkeypatch, tmp_path):
    monkeypatch.setattr(db, "is_mongodb_connected", lambda: False)
    monkeypatch.setattr(db, "SEEN_JOBS_FILE", tmp_path / "seen_jobs.json")
    monkeypatch.setattr(db, "SAVED_JOBS_FILE", tmp_path / "saved_jobs.json")
    monkeypatch.setattr(db, "APPLIED_JOBS_FILE", tmp_path / "applied_jobs.json")
    monkeypatch.setattr(db, "USERS_FILE", tmp_path / "users.json")


def test_seen_jobs_are_isolated_between_users(monkeypatch, tmp_path):
    _use_local_user_stores(monkeypatch, tmp_path)
    db.save_seen({"job-a": {"title": "A"}}, user_id="user-a")
    db.save_seen({"job-b": {"title": "B"}}, user_id="user-b")

    assert set(db.load_seen(user_id="user-a")) == {"job-a"}
    assert set(db.load_seen(user_id="user-b")) == {"job-b"}


def test_saved_jobs_are_isolated_between_users(monkeypatch, tmp_path):
    _use_local_user_stores(monkeypatch, tmp_path)
    db.save_saved({"job-a": {"title": "A"}}, user_id="user-a")
    db.save_saved({"job-b": {"title": "B"}}, user_id="user-b")

    assert set(db.load_saved(user_id="user-a")) == {"job-a"}
    assert set(db.load_saved(user_id="user-b")) == {"job-b"}


def test_applied_jobs_are_isolated_between_users(monkeypatch, tmp_path):
    _use_local_user_stores(monkeypatch, tmp_path)
    db.save_applied({"job-a": {"title": "A"}}, user_id="user-a")
    db.save_applied({"job-b": {"title": "B"}}, user_id="user-b")

    assert set(db.load_applied(user_id="user-a")) == {"job-a"}
    assert set(db.load_applied(user_id="user-b")) == {"job-b"}


def test_save_user_reports_local_persistence_success(monkeypatch, tmp_path):
    _use_local_user_stores(monkeypatch, tmp_path)
    user = {"user_id": "user-a", "email": "a@example.test"}
    assert db.save_user(user) is True
    assert db.load_users()["a@example.test"]["user_id"] == "user-a"


def test_save_user_reports_failure_when_local_store_cannot_be_written(monkeypatch, tmp_path):
    _use_local_user_stores(monkeypatch, tmp_path)
    monkeypatch.setattr(db, "USERS_FILE", tmp_path / "missing" / "users.json")
    user = {"user_id": "user-a", "email": "a@example.test"}
    assert db.save_user(user) is False
