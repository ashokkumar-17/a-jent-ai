"""Celery application and background job-search task entry point."""
from __future__ import annotations

import os

try:
    from celery import Celery
except ImportError:
    Celery = None

broker = os.getenv("CELERY_BROKER_URL", os.getenv("REDIS_URL"))
celery_app = None

if Celery and broker:
    celery_app = Celery(
        "a_jent",
        broker=broker,
        backend=os.getenv("CELERY_RESULT_BACKEND", broker),
    )
    celery_app.conf.update(
        task_serializer="json",
        accept_content=["json"],
        result_serializer="json",
        task_track_started=True,
        task_acks_late=True,
        worker_prefetch_multiplier=1,
        task_reject_on_worker_lost=True,
        task_soft_time_limit=1800,
        task_time_limit=1860,
        task_default_retry_delay=30,
        broker_connection_retry_on_startup=True,
        broker_connection_max_retries=5,
        broker_transport_options={"visibility_timeout": 7200},
        task_publish_retry=True,
        result_expires=3600,
        timezone="UTC",
        enable_utc=True,
    )

    @celery_app.task(name="a_jent.health_check")
    def health_check():
        return {"status": "ok", "service": "a-jent-worker"}

    @celery_app.task(name="a_jent.run_user_job_search", bind=True, max_retries=3)
    def run_user_job_search(self, user_id: str, dry_run: bool = False, lock_token: str = ""):
        """Run the existing Python-owned acquisition/matching pipeline for one user."""
        from a_jent.infrastructure import release_lock
        lock_key = f"a_jent:search:{user_id}"
        succeeded = False
        try:
            from dashboard.app import app
            import db
            import job_search_agent
            users = db.load_users() or {}
            user = next((u for u in users.values()
                         if isinstance(u, dict) and u.get("user_id") == user_id), None)
            if not user:
                succeeded = True
                return {"status": "failed", "error": "user_not_found"}
            with app.app_context():
                matches = job_search_agent.run_search_for_user(
                    user, dry_run=dry_run, allow_auto_apply=False
                )
            succeeded = True
            return {"status": "completed", "matches": len(matches or [])}
        except Exception as exc:
            if self.request.retries >= self.max_retries and lock_token:
                release_lock(lock_key, lock_token)
            retry_delay = min(300, 30 * (2 ** self.request.retries))
            raise self.retry(exc=exc, countdown=retry_delay)
        finally:
            if succeeded and lock_token:
                release_lock(lock_key, lock_token)
