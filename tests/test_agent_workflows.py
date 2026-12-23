"""Integration tests for authenticated AI context and confirmed discovery."""
from __future__ import annotations

import uuid
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import db
from a_jent.llm_client import LLMError
from dashboard.app import app, limiter


class TestAgentWorkflows:
    def setup_method(self):
        app.config["TESTING"] = True
        app.config["WTF_CSRF_ENABLED"] = False
        app.config["SYNCHRONOUS_SEARCH"] = True
        limiter.reset()
        self.client = app.test_client()
        suffix = uuid.uuid4().hex[:10]
        self.email = f"agent-workflow-{suffix}@example.test"
        self.password = "WorkflowTest123!"
        self.user = db.create_user(self.email, self.password, name="Workflow Test")
        assert self.user
        self.user["resume_text"] = "Python developer skilled in Flask, SQL, Docker and REST APIs."
        self.user["resumes"] = [{
            "id": "resume-" + suffix,
            "filename": "resume.docx",
            "resume_text": self.user["resume_text"],
            "is_primary": True,
        }]
        db.save_user(self.user)
        db.save_user_profile({
            "target_roles": ["Python Developer"],
            "location": "Hyderabad",
            "skills": ["Python", "Flask"],
        }, user_id=self.user["user_id"])
        db.save_seen({
            "job-" + suffix: {
                "title": "Junior Python Developer",
                "company": "Example Systems",
                "location": "Hyderabad",
                "source": "Test Source",
                "score": 0.82,
            }
        }, user_id=self.user["user_id"])
        login = self.client.post(
            "/api/auth/login",
            json={"email": self.email, "password": self.password},
        )
        assert login.status_code == 200

    def test_chat_receives_only_user_scoped_summary_context(self):
        fake_result = SimpleNamespace(
            agent="matching",
            answer="Based on the available match records.",
            data={
                "plan": {"task": "match", "agent": "matching"},
                "llm_configured": True,
                "context_attached": ["jobs", "profile_summary", "resume_summary"],
            },
        )
        with patch("a_jent.architecture_api.router.run", return_value=fake_result) as run, \
             patch("a_jent.architecture_api.save_conversation"):
            response = self.client.post(
                "/api/ai/chat",
                json={"message": "Explain my matching results"},
            )

        assert response.status_code == 200
        context = run.call_args.kwargs["context"]
        assert "resume_summary" in context
        assert "profile_summary" in context
        assert context["jobs"][0]["title"] == "Junior Python Developer"
        assert "user_id" not in context
        assert "resume_text" not in context
        assert "password" not in context

    def test_general_chat_does_not_attach_unneeded_user_context(self):
        fake_result = SimpleNamespace(
            agent="orchestrator",
            answer="Hi! How can I help?",
            data={
                "plan": {"task": "chat", "agent": "orchestrator"},
                "llm_configured": True,
                "context_attached": [],
            },
        )
        with patch("a_jent.architecture_api._build_agent_context") as build_context, \
             patch("a_jent.architecture_api.router.run", return_value=fake_result) as run, \
             patch("a_jent.architecture_api.save_conversation"):
            response = self.client.post("/api/ai/chat", json={"message": "hi"})

        assert response.status_code == 200
        assert run.call_args.kwargs["context"] == {}
        build_context.assert_not_called()

    def test_ai_health_reports_local_ollama_runtime(self):
        with patch(
            "a_jent.architecture_api.router.client.base_url",
            "http://127.0.0.1:11434/v1",
        ):
            response = self.client.get("/api/ai/health")

        assert response.status_code == 200
        assert response.get_json()["runtime"] == "local"

    def test_ai_health_reports_transformers_as_local_runtime(self):
        with patch("a_jent.architecture_api.router.client.provider", "transformers"), \
             patch("a_jent.architecture_api.router.client.base_url", ""):
            response = self.client.get("/api/ai/health")

        assert response.status_code == 200
        assert response.get_json()["runtime"] == "local"
        assert response.get_json()["provider"] == "transformers"

    def test_discovery_requires_explicit_confirmation(self):
        search_view = MagicMock()
        with patch.dict(app.view_functions, {"api_start_search": search_view}):
            response = self.client.post("/api/ai/discover", json={"confirm": False})
        assert response.status_code == 400
        assert response.get_json()["error"] == "confirmation_required"
        search_view.assert_not_called()

    def test_confirmed_discovery_delegates_to_existing_search_pipeline(self):
        with patch("job_search_agent.run_search_for_user") as search:
            response = self.client.post("/api/ai/discover", json={"confirm": True})

        assert response.status_code == 200
        assert response.get_json()["status"] == "started"
        search.assert_called_once()
        assert search.call_args.args[0]["user_id"] == self.user["user_id"]
        assert search.call_args.kwargs["allow_auto_apply"] is False

    def test_ai_chat_rejects_unauthenticated_session(self):
        client = app.test_client()
        response = client.post("/api/ai/chat", json={"message": "Find jobs"})
        assert response.status_code == 401

    def test_chat_surfaces_safe_hosted_provider_error(self):
        error = "AI provider rejected the request (HTTP 403)."
        with patch("a_jent.architecture_api.router.run", side_effect=LLMError(error)), \
             patch("a_jent.architecture_api.save_conversation"):
            response = self.client.post(
                "/api/ai/chat",
                json={"message": "Reply with a short greeting"},
            )

        assert response.status_code == 502
        assert response.get_json()["error"] == error
