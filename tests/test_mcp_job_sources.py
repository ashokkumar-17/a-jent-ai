"""Unit tests for the public job-platform MCP adapter."""
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from a_jent import job_sources
from a_jent import mcp_job_sources as mcp


def test_normalize_mcp_job_maps_provider_record_to_existing_contract():
    job = mcp.normalize_mcp_job(
        {
            "id": "abc-123",
            "title": "Junior Python Engineer",
            "company_name": "Example Labs",
            "job_url": "https://jobs.example.test/abc-123",
            "location": {"name": "Hyderabad, India"},
            "description": "<p>Python and Flask development</p>",
            "published_at": "2026-12-01",
        },
        "greenhouse",
    )

    assert job == {
        "id": "mcp_greenhouse_abc-123",
        "title": "Junior Python Engineer",
        "company": "Example Labs",
        "url": "https://jobs.example.test/abc-123",
        "location": "Hyderabad, India",
        "description": "Python and Flask development",
        "source": "Greenhouse (MCP)",
        "posted_at": "2026-12-01",
    }


def test_normalize_mcp_job_rejects_missing_title_or_non_public_url():
    assert mcp.normalize_mcp_job({"url": "https://example.test/job"}, "remotive") is None
    assert mcp.normalize_mcp_job(
        {"title": "Python Developer", "url": "javascript:alert(1)"},
        "remotive",
    ) is None


@pytest.mark.parametrize(
    ("tool_name", "provider", "expected_source"),
    [
        ("search_jobicy_jobs", "jobicy", "Jobicy (MCP)"),
        ("search_hacker_news_jobs", "hacker_news", "Hacker News Who's Hiring (MCP)"),
    ],
)
def test_new_worker_sources_are_recognized_as_read_only(tool_name, provider, expected_source):
    tool = SimpleNamespace(
        name=tool_name,
        inputSchema={"type": "object"},
        annotations={"readOnlyHint": True},
    )

    assert mcp._tool_provider(tool) == provider
    assert mcp._tool_is_allowed(tool, provider)
    job = mcp.normalize_mcp_job(
        {"id": "123", "title": "Software Engineer", "url": "https://example.test/job"},
        provider,
    )
    assert job["source"] == expected_source


def test_normalize_mcp_job_uses_country_or_remote_flag_for_location():
    base = {"title": "AI Trainer", "url": "https://example.test/jobs/1"}
    assert mcp.normalize_mcp_job({**base, "country": "India"}, "ai_trainer_work")["location"] == "India"
    assert mcp.normalize_mcp_job({**base, "remote": True}, "ai_trainer_work")["location"] == "Remote"


def test_extract_records_unwraps_structured_job_results():
    assert mcp._records_from_payload({
        "data": {"jobs": [{"title": "Python", "url": "https://example.test/job"}]}
    }) == [{"title": "Python", "url": "https://example.test/job"}]


def test_present_of_ai_plain_text_results_keep_the_canonical_page_url():
    result = SimpleNamespace(content=[SimpleNamespace(
        type="text",
        text=(
            "24103 open roles, showing 1.\n\n"
            "1. Founding Engineer at Superunit (Los Angeles, CA, US)\n"
            "   https://presentofai.com/jobs/1041770-founding-engineer "
            "apply: https://jobs.example.test/apply\n"
            "More: cursor \"o2\".\n"
        ),
    )])

    records = mcp._result_records(result, "present_of_ai")
    job = mcp.normalize_mcp_job(records[0], "present_of_ai")

    assert job["title"] == "Founding Engineer"
    assert job["company"] == "Superunit"
    assert job["location"] == "Los Angeles, CA, US"
    assert job["url"] == "https://presentofai.com/jobs/1041770-founding-engineer"
    assert job["source"] == "Present of AI (MCP)"


def test_tool_arguments_follow_advertised_schema_and_require_company_slug():
    tool = SimpleNamespace(inputSchema={
        "type": "object",
        "properties": {
            "query": {"type": "string"},
            "location": {"type": "string"},
            "company_slug": {"type": "string"},
            "limit": {"type": "integer"},
        },
        "required": ["company_slug", "query", "location", "limit"],
    })

    assert mcp._build_tool_arguments(
        tool, "greenhouse", "data analyst", "India", None
    ) is None
    args = mcp._build_tool_arguments(
        tool, "greenhouse", "data analyst", "India", "acme"
    )
    assert args["query"] == "data analyst"
    assert args["location"] == "India"
    assert args["company_slug"] == "acme"
    assert args["limit"] == 50


def test_mcp_status_never_exposes_api_key():
    with patch.dict("os.environ", {
        "JOBS_MCP_ENABLED": "true",
        "JOBS_MCP_URL": "https://mcp.example.test/mcp",
        "JOBS_MCP_API_KEY": "do-not-return-this",
    }, clear=False):
        status = mcp.mcp_status()

    assert status["configured"] is True
    assert status["authentication_configured"] is True
    assert "do-not-return-this" not in repr(status)


def test_mcp_endpoint_must_be_configured_explicitly(monkeypatch):
    monkeypatch.setenv("JOBS_MCP_ENABLED", "true")
    monkeypatch.setenv("JOBS_MCP_API_KEY", "local-test-token")
    monkeypatch.delenv("JOBS_MCP_URL", raising=False)

    status = mcp.mcp_status()

    assert status["endpoint_configured"] is False
    assert status["configured"] is False


def test_disabled_mcp_does_not_attempt_network_connection():
    with patch.dict("os.environ", {"JOBS_MCP_ENABLED": "false"}, clear=False):
        jobs, counts = mcp.fetch_mcp_jobs()
    assert jobs == []
    assert counts == {}


def test_enabled_mcp_without_credentials_fails_explicitly(monkeypatch):
    monkeypatch.setenv("JOBS_MCP_ENABLED", "true")
    monkeypatch.setenv("JOBS_MCP_URL", "https://mcp.example.test/mcp")
    monkeypatch.delenv("JOBS_MCP_API_KEY", raising=False)

    with pytest.raises(mcp.MCPDiscoveryError) as error:
        mcp.fetch_mcp_jobs()

    assert error.value.code == "mcp_not_configured"


def test_mcp_connection_errors_are_not_reported_as_empty_success(monkeypatch):
    from unittest.mock import AsyncMock

    monkeypatch.setenv("JOBS_MCP_ENABLED", "true")
    monkeypatch.setenv("JOBS_MCP_URL", "https://mcp.example.test/mcp")
    monkeypatch.setenv("JOBS_MCP_API_KEY", "local-test-token")
    monkeypatch.setattr(
        mcp,
        "_query_mcp_server",
        AsyncMock(side_effect=ConnectionError("private transport detail")),
    )

    with pytest.raises(mcp.MCPDiscoveryError) as error:
        mcp.fetch_mcp_jobs()

    assert error.value.code == "mcp_connection_failed"
    assert "private transport detail" not in str(error.value)


def test_job_acquisition_uses_mcp_for_supported_platforms_when_enabled():
    mcp_job = {
        "id": "mcp_remotive_1",
        "title": "Python Engineer",
        "company": "Example",
        "url": "https://example.test/job/1",
        "location": "Remote",
        "description": "Python",
        "source": "Remotive (MCP)",
        "posted_at": "",
    }
    with patch.object(job_sources, "mcp_status", return_value={"enabled": True}), \
         patch.object(job_sources, "fetch_mcp_jobs", return_value=(
             [mcp_job],
             {"Remotive": 1, "Himalayas": 0, "Greenhouse": 0, "Lever": 0, "Ashby": 0},
         )), \
         patch.object(job_sources, "fetch_remoteok", return_value=[]), \
         patch.object(job_sources, "fetch_arbeitnow", return_value=[]), \
         patch.object(job_sources, "fetch_jobicy", return_value=[]), \
         patch.object(job_sources, "fetch_hn_whoishiring", return_value=[]), \
         patch.object(job_sources, "fetch_wwr_rss", return_value=[]), \
         patch.object(job_sources, "fetch_linkedin_rss", return_value=[]), \
         patch.object(job_sources, "fetch_himalayas") as himalayas, \
         patch.object(job_sources, "fetch_remotive") as remotive, \
         patch.object(job_sources, "fetch_greenhouse") as greenhouse, \
         patch.object(job_sources, "fetch_lever") as lever, \
         patch.object(job_sources, "fetch_browser_sources", return_value=([], {})):
        jobs, counts = job_sources.fetch_all_sources(
            greenhouse_slugs=["acme"],
            lever_slugs=["example"],
            browser_enabled=False,
        )

    assert jobs == [mcp_job]
    assert counts["Remotive"] == 1
    himalayas.assert_not_called()
    remotive.assert_not_called()
    greenhouse.assert_not_called()
    lever.assert_not_called()



def test_tool_policy_rejects_write_tools_even_when_they_mention_jobs():
    search = SimpleNamespace(name="remotive_search_jobs", inputSchema={"type": "object"}, annotations={"readOnlyHint": True})
    apply_tool = SimpleNamespace(name="remotive_apply_to_job", inputSchema={"type": "object"})
    delete_tool = SimpleNamespace(name="himalayas_delete_saved_jobs", inputSchema={"type": "object"})
    assert mcp._tool_is_allowed(search, "remotive") is True
    assert mcp._tool_is_allowed(apply_tool, "remotive") is False
    assert mcp._tool_is_allowed(delete_tool, "himalayas") is False


def test_tool_policy_honors_mcp_read_only_annotations(monkeypatch):
    safe = SimpleNamespace(
        name="remotive_search_jobs",
        inputSchema={"type": "object"},
        annotations={"readOnlyHint": True, "destructiveHint": False},
    )
    unsafe = SimpleNamespace(
        name="remotive_search_jobs",
        inputSchema={"type": "object"},
        annotations={"readOnlyHint": False, "destructiveHint": False},
    )
    monkeypatch.setenv("JOBS_MCP_ALLOWED_TOOLS", "remotive_search_jobs")
    assert mcp._tool_is_allowed(safe, "remotive") is True
    assert mcp._tool_is_allowed(unsafe, "remotive") is False


def test_tool_policy_supports_exact_deployment_allowlist(monkeypatch):
    tool = SimpleNamespace(name="remotive_search_jobs", inputSchema={"type": "object"})
    monkeypatch.setenv("JOBS_MCP_ALLOWED_TOOLS", "remotive_search_jobs")
    assert mcp._tool_is_allowed(tool, "remotive") is True
    assert mcp._tool_is_allowed(
        SimpleNamespace(name="remotive_list_jobs", inputSchema={"type": "object"}),
        "remotive",
    ) is False


def test_tool_arguments_reject_type_mismatch_and_out_of_enum_values():
    wrong_type = SimpleNamespace(inputSchema={
        "type": "object",
        "properties": {"query": {"type": "integer"}},
        "required": ["query"],
    })
    assert mcp._build_tool_arguments(wrong_type, "remotive", "python", "India", None) is None

    enum_mismatch = SimpleNamespace(inputSchema={
        "type": "object",
        "properties": {"query": {"type": "string", "enum": ["java"]}},
        "required": ["query"],
    })
    assert mcp._build_tool_arguments(enum_mismatch, "remotive", "python", "India", None) is None


def test_tool_arguments_respect_provider_maximum_and_location_alias():
    tool = SimpleNamespace(inputSchema={
        "type": "object",
        "properties": {
            "q": {"type": "string"},
            "city": {"type": "string"},
            "max_results": {"type": "integer", "minimum": 1, "maximum": 10},
        },
        "required": ["q", "city", "max_results"],
    })
    args = mcp._build_tool_arguments(tool, "level", "AI engineer", "London", None)
    assert args == {"q": "AI engineer", "city": "London", "max_results": 10}


def test_tool_arguments_omit_empty_optional_filters():
    tool = SimpleNamespace(inputSchema={
        "type": "object",
        "properties": {
            "query": {"type": "string"},
            "place": {"type": "string"},
            "limit": {"type": "integer"},
        },
        "required": ["limit"],
    })
    assert mcp._build_tool_arguments(tool, "present_of_ai", "", "", None) == {
        "limit": 50,
    }


def test_exact_allowlist_cannot_override_destructive_tool_ban(monkeypatch):
    monkeypatch.setenv("JOBS_MCP_ALLOWED_TOOLS", "remotive_apply_to_job")
    tool = SimpleNamespace(name="remotive_apply_to_job", inputSchema={"type": "object"})
    assert mcp._tool_is_allowed(tool, "remotive") is False


def test_unannotated_tool_requires_exact_allowlist(monkeypatch):
    monkeypatch.delenv("JOBS_MCP_ALLOWED_TOOLS", raising=False)
    tool = SimpleNamespace(name="remotive_search_jobs", inputSchema={"type": "object"})
    assert mcp._tool_is_allowed(tool, "remotive") is False


def test_ai_dev_jobs_only_allows_the_reviewed_exact_search_tool(monkeypatch):
    monkeypatch.delenv("JOBS_MCP_ALLOWED_TOOLS", raising=False)
    safe = SimpleNamespace(name="search_jobs", inputSchema={"type": "object"})
    unsafe = SimpleNamespace(name="submit_application", inputSchema={"type": "object"})
    assert mcp._tool_is_allowed(safe, "ai_dev_jobs", {"search_jobs"}) is True
    assert mcp._tool_is_allowed(unsafe, "ai_dev_jobs", {"search_jobs"}) is False


def test_direct_mcp_sources_are_opt_in_and_do_not_receive_worker_token(monkeypatch):
    from unittest.mock import AsyncMock

    job = {
        "id": "mcp_ai_dev_jobs_1",
        "title": "AI Engineer",
        "company": "Example",
        "url": "https://aidevboard.com/jobs/1",
        "location": "Remote",
        "description": "Machine learning",
        "source": "AI Dev Jobs (MCP)",
        "posted_at": "",
    }
    monkeypatch.setenv("JOBS_MCP_ENABLED", "true")
    monkeypatch.setenv("JOBS_MCP_URL", "https://worker.example.test/mcp")
    monkeypatch.setenv("JOBS_MCP_API_KEY", "worker-only-secret")
    monkeypatch.setenv("JOBS_MCP_AI_DEV_JOBS_ENABLED", "true")
    monkeypatch.delenv("JOBS_MCP_AI_DEV_JOBS_API_KEY", raising=False)
    query = AsyncMock(return_value=([job], {"AI Dev Jobs": 1}))
    monkeypatch.setattr(mcp, "_query_mcp_server", query)

    jobs, counts = mcp.fetch_mcp_jobs()

    assert jobs == [job]
    assert counts["AI Dev Jobs"] == 1
    assert query.await_count == 2
    calls = {call.args[0]: call for call in query.await_args_list}
    assert calls["https://worker.example.test/mcp"].args[1] == "worker-only-secret"
    assert calls["https://aidevboard.com/mcp"].args[1] == ""
    direct_call = calls["https://aidevboard.com/mcp"]
    assert direct_call.kwargs["provider_hint"] == "ai_dev_jobs"
    assert direct_call.kwargs["allowed_tools"] == {"search_jobs"}


def test_mcp_enabled_is_exclusive_and_never_falls_back_to_direct_or_browser_sources():
    mcp_job = {
        "id": "mcp_remotive_2",
        "title": "Data Engineer",
        "company": "Example",
        "url": "https://example.test/jobs/2",
        "location": "India",
        "description": "Python and SQL",
        "source": "Remotive (MCP)",
        "posted_at": "",
    }
    with patch.object(job_sources, "mcp_status", return_value={"enabled": True}), \
         patch.object(job_sources, "fetch_mcp_jobs", return_value=([mcp_job], {"Remotive": 1})), \
         patch.object(job_sources, "fetch_remoteok") as remoteok, \
         patch.object(job_sources, "fetch_arbeitnow") as arbeitnow, \
         patch.object(job_sources, "fetch_jobicy") as jobicy, \
         patch.object(job_sources, "fetch_himalayas") as himalayas, \
         patch.object(job_sources, "fetch_remotive") as remotive, \
         patch.object(job_sources, "fetch_hn_whoishiring") as hn, \
         patch.object(job_sources, "fetch_wwr_rss") as rss, \
         patch.object(job_sources, "fetch_linkedin_rss") as linkedin, \
         patch.object(job_sources, "fetch_greenhouse") as greenhouse, \
         patch.object(job_sources, "fetch_lever") as lever, \
         patch.object(job_sources, "fetch_browser_sources") as browser:
        jobs, counts = job_sources.fetch_all_sources(
            greenhouse_slugs=["acme"],
            lever_slugs=["example"],
            browser_enabled=True,
        )

    assert jobs == [mcp_job]
    assert counts == {"Remotive": 1}
    for adapter in (
        remoteok, arbeitnow, jobicy, himalayas, remotive, hn, rss,
        linkedin, greenhouse, lever, browser,
    ):
        adapter.assert_not_called()
