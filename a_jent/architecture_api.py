"""Flask integration for the A-JENT hybrid-agent architecture."""
from __future__ import annotations

from flask import Blueprint, current_app, jsonify, request, session
from urllib.parse import urlsplit

import db
from a_jent.agent_runtime import router
from a_jent.llm_client import LLMError
from a_jent.storage import health as storage_health, save_conversation
from a_jent.mcp_job_sources import mcp_status

bp = Blueprint("architecture_api", __name__, url_prefix="/api/ai")


def _user_id():
    """Return a session identity only when its account still exists."""
    user_id = session.get("user_id")
    if not user_id:
        return None
    users = db.load_users() or {}
    if any(
        isinstance(record, dict) and record.get("user_id") == user_id
        for record in users.values()
    ):
        return user_id
    return None


def _ai_runtime() -> str:
    if router.client.provider == "transformers":
        return "local"
    hostname = urlsplit(router.client.base_url).hostname
    return "local" if hostname in {"localhost", "127.0.0.1", "::1"} else "cloud"


def _as_list(value, limit: int) -> list:
    """Normalize profile fields without turning strings into character lists."""
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, (list, tuple, set)):
        return []
    return [str(item)[:120] for item in value if item][:limit]


def _build_agent_context(user_id: str, query: str = "") -> dict:
    """Build small, user-scoped summaries; never forward raw user records."""
    users = db.load_users() or {}
    user = next(
        (record for record in users.values()
         if isinstance(record, dict) and record.get("user_id") == user_id),
        {},
    )
    resumes = user.get("resumes") or []
    primary = next(
        (resume for resume in resumes
         if isinstance(resume, dict) and resume.get("is_primary")),
        {},
    )
    resume_text = (primary.get("resume_text") or user.get("resume_text") or "").strip()

    profile = db.get_user_profile(user_id) or {}
    resume_summary = {}
    if resume_text:
        skills = []
        try:
            from a_jent.candidate_profiler import profile_candidate
            candidate = profile_candidate(resume_text)
            skills = list(getattr(candidate, "skills", []) or [])[:30]
        except Exception:
            skills = list(profile.get("skills", []) or [])[:30]
        resume_summary = {
            "skills": skills,
            "chars_extracted": len(resume_text),
            "filename": primary.get("filename") or user.get("resume_filename") or "",
        }

    seen = db.load_seen(user_id=user_id) or {}
    def _score(info):
        try:
            return float(info.get("score") or 0)
        except (TypeError, ValueError):
            return 0.0

    ranked = sorted(
        ((str(job_id), info) for job_id, info in seen.items()
         if isinstance(info, dict) and info.get("title")),
        key=lambda item: _score(item[1]),
        reverse=True,
    )[:5]
    job_summaries = [
        {
            "title": str(info.get("title") or "")[:180],
            "company": str(info.get("company") or "")[:120],
            "location": str(info.get("location") or "")[:120],
            "source": str(info.get("source") or "")[:80],
            "score": round(_score(info), 4),
        }
        for _, info in ranked
    ]

    context = {}
    if resume_summary:
        context["resume_summary"] = resume_summary
        if query:
            try:
                from a_jent.infrastructure import query_user_documents
                retrieved = query_user_documents(user_id, query, limit=2)
                if retrieved:
                    context["semantic_context"] = [
                        {
                            "content": str(item.get("document") or "")[:500],
                            "kind": str((item.get("metadata") or {}).get("kind") or "profile"),
                        }
                        for item in retrieved
                    ]
            except Exception:
                current_app.logger.exception("Chroma semantic retrieval failed")
    if job_summaries:
        context["jobs"] = job_summaries
        context["match_results"] = job_summaries
    profile_summary = {
        "target_roles": _as_list(profile.get("target_roles"), 10),
        "location": str(profile.get("location") or "")[:120],
        "headline": str(profile.get("headline") or "")[:160],
        "skills": _as_list(profile.get("skills"), 30),
    }
    if any(profile_summary.values()):
        context["profile_summary"] = profile_summary
    return context


@bp.get("/health")
def ai_health():
    return jsonify({
        "success": True,
        "architecture": "hybrid",
        "provider": router.client.provider,
        "model": router.client.model,
        "runtime": _ai_runtime(),
        "llm_configured": router.client.configured,
        "services": storage_health(),
        "job_platform_mcp": mcp_status(),
        "agents": ["discovery", "resume", "matching", "explanation"],
        "workflows": {"job_discovery": "POST /api/ai/discover"},
    })


@bp.post("/chat")
def ai_chat():
    user_id = _user_id()
    if not user_id:
        return jsonify({"success": False, "error": "authentication_required"}), 401
    body = request.get_json(silent=True) or {}
    message = str(body.get("message", "")).strip()
    if not message or len(message) > 6000:
        return jsonify({"success": False, "error": "message_required_or_too_long"}), 400
    try:
        plan = router.planner.plan(message)
        context = (
            _build_agent_context(user_id, message)
            if plan["agent"] in {"resume", "matching", "explanation"}
            else {}
        )
        result = router.run(message, context=context)
        save_conversation(user_id, message, result.answer)
        return jsonify({
            "success": True,
            "agent": result.agent,
            "answer": result.answer,
            "plan": result.data["plan"],
            "llm_configured": result.data["llm_configured"],
            "runtime": _ai_runtime(),
            "provider": router.client.provider,
            "context_attached": result.data.get("context_attached", []),
        })
    except LLMError as exc:
        current_app.logger.warning("A-JENT AI model request failed: %s", exc)
        return jsonify({"success": False, "error": str(exc)}), 502
    except Exception:
        current_app.logger.exception("A-JENT agent chat failed")
        return jsonify({"success": False, "error": "agent_execution_failed"}), 500


@bp.post("/discover")
def ai_discover():
    """Start the existing authenticated job-search workflow after explicit confirmation."""
    if not _user_id():
        return jsonify({"success": False, "error": "authentication_required"}), 401
    body = request.get_json(silent=True) or {}
    if body.get("confirm") is not True:
        return jsonify({
            "success": False,
            "error": "confirmation_required",
            "message": "Confirm before starting a live job search.",
        }), 400
    search_view = current_app.view_functions.get("api_start_search")
    if search_view is None:
        return jsonify({
            "success": False,
            "error": "workflow_unavailable",
            "message": "The job-search workflow is not registered.",
        }), 503
    return search_view()


@bp.get("/preferences")
def get_preferences():
    if not _user_id():
        return jsonify({"success": False, "error": "authentication_required"}), 401
    return jsonify({"success": True, "preferences": {"autonomy": "controlled", "operation_mode": "command"}})


@bp.put("/preferences")
def put_preferences():
    if not _user_id():
        return jsonify({"success": False, "error": "authentication_required"}), 401
    body = request.get_json(silent=True) or {}
    autonomy = body.get("autonomy", "controlled")
    mode = body.get("operation_mode", "command")
    if autonomy not in ("controlled",) or mode not in ("command",):
        return jsonify({"success": False, "error": "unsupported_preference"}), 400
    return jsonify({"success": True, "preferences": {"autonomy": autonomy, "operation_mode": mode}})


def register_architecture_routes(app):
    app.register_blueprint(bp)
