"""Compatibility facade for infrastructure health and conversation persistence."""
from __future__ import annotations

import os
from datetime import datetime, timezone


def _mongodb_required() -> bool:
    """Match the application's production/required MongoDB policy."""
    required = os.getenv("MONGODB_REQUIRED", "").strip().lower()
    return required in {"1", "true", "yes", "on"} or (
        os.getenv("FLASK_ENV", "").strip().lower() == "production"
    )


def health() -> dict:
    result = {"mongodb": "disabled"}
    uri = os.getenv("MONGODB_URI")
    if uri:
        try:
            from pymongo import MongoClient
            client = MongoClient(uri, serverSelectionTimeoutMS=1500)
            client.admin.command("ping")
            result["mongodb"] = "ready"
        except Exception:
            result["mongodb"] = "unavailable"
    from a_jent.infrastructure import service_health
    result.update(service_health())
    return result


def save_conversation(user_id: str, message: str, answer: str) -> None:
    """Persist chat history; never silently drop it in required/production mode."""
    uri = os.getenv("MONGODB_URI")
    if not uri:
        if _mongodb_required():
            raise RuntimeError("mongodb_required_but_uri_missing")
        return
    try:
        from pymongo import MongoClient
        database = MongoClient(uri, serverSelectionTimeoutMS=1500).get_database()
        database.agent_conversations.insert_one({
            "user_id": user_id,
            "message": message,
            "answer": answer,
            "created_at": datetime.now(timezone.utc),
        })
    except Exception as error:
        if _mongodb_required():
            raise RuntimeError("mongodb_operation_failed:save_conversation") from error
        # Local development may keep chat usable when optional persistence is offline.
        return
