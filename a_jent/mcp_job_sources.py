"""MCP-backed public job-board acquisition for A-JENT.

Only read-only job search/list tools from configured MCP servers are called.
Resume text and account data are never sent to external MCP providers.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import re
from typing import Any
from urllib.parse import urlparse

log = logging.getLogger("agent.mcp_jobs")


class MCPDiscoveryError(RuntimeError):
    """Safe operational error for an enabled but unavailable MCP source."""

    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


PROVIDERS = {
    "remotive": "Remotive",
    "himalayas": "Himalayas",
    "greenhouse": "Greenhouse",
    "lever": "Lever",
    "ashby": "Ashby",
    "ai_dev_jobs": "AI Dev Jobs",
    "ai_trainer_work": "AI Trainer Work",
    "level": "Level",
    "present_of_ai": "Present of AI",
    "arbeitnow": "Arbeitnow",
    "remoteok": "RemoteOK",
    "jobicy": "Jobicy",
    "hacker_news": "Hacker News Who's Hiring",
    "artificial_intelligence": "Artificial Intelligence Jobs",
}
BOARD_PROVIDERS = {"greenhouse", "lever", "ashby"}
SEARCH_VERBS = ("search", "list", "jobs", "postings")
QUERY_KEYS = ("query", "keywords", "search", "term", "role", "job_title", "title", "q")
LOCATION_KEYS = ("location", "country", "region", "where", "city")
BOARD_KEYS = ("company_slug", "board_slug", "board_token", "company", "organization", "slug", "board")
LIMIT_KEYS = ("limit", "per_page", "page_size", "max_results", "count")

DIRECT_MCP_SERVERS = {
    "ai_dev_jobs": {
        "provider": "ai_dev_jobs",
        "url_env": "JOBS_MCP_AI_DEV_JOBS_URL",
        "enabled_env": "JOBS_MCP_AI_DEV_JOBS_ENABLED",
        "key_env": "JOBS_MCP_AI_DEV_JOBS_API_KEY",
        "query_env": "JOBS_MCP_AI_DEV_JOBS_QUERY",
        "default_url": "https://aidevboard.com/mcp",
        "default_query": "AI engineer",
        "allowed_tools": {"search_jobs"},
    },
    "ai_trainer_work": {
        "provider": "ai_trainer_work",
        "url_env": "JOBS_MCP_AI_TRAINER_WORK_URL",
        "enabled_env": "JOBS_MCP_AI_TRAINER_WORK_ENABLED",
        "key_env": "JOBS_MCP_AI_TRAINER_WORK_API_KEY",
        "query_env": "JOBS_MCP_AI_TRAINER_WORK_QUERY",
        "default_url": "https://aitrainer.work/mcp",
        "default_query": "AI training",
        "allowed_tools": {"search_jobs"},
    },
    "level": {
        "provider": "level",
        "url_env": "JOBS_MCP_LEVEL_URL",
        "enabled_env": "JOBS_MCP_LEVEL_ENABLED",
        "key_env": "JOBS_MCP_LEVEL_API_KEY",
        "query_env": "JOBS_MCP_LEVEL_QUERY",
        "default_url": "https://jobsbylevel.com/mcp",
        "default_query": "",
        "allowed_tools": {"search_jobs"},
    },
    "present_of_ai": {
        "provider": "present_of_ai",
        "url_env": "JOBS_MCP_PRESENT_OF_AI_URL",
        "enabled_env": "JOBS_MCP_PRESENT_OF_AI_ENABLED",
        "key_env": "JOBS_MCP_PRESENT_OF_AI_API_KEY",
        "query_env": "JOBS_MCP_PRESENT_OF_AI_QUERY",
        "default_url": "https://presentofai.com/mcp",
        "default_query": "AI",
        "allowed_tools": {"find_ai_jobs"},
    },
}


def _env_bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    return default if value is None else value.strip().lower() in {"1", "true", "yes", "on"}


def _valid_https_endpoint(endpoint: str) -> bool:
    try:
        parsed = urlparse(endpoint)
        return parsed.scheme == "https" and bool(parsed.netloc)
    except ValueError:
        return False


def _configured_mcp_servers() -> list[dict[str, Any]]:
    servers: list[dict[str, Any]] = []
    endpoint = os.getenv("JOBS_MCP_URL", "").strip()
    if endpoint:
        servers.append({
            "name": "worker",
            "endpoint": endpoint,
            "token": os.getenv("JOBS_MCP_API_KEY", "").strip(),
            "requires_token": True,
            "provider_hint": None,
            "allowed_tools": None,
            "query": "",
        })

    for name, config in DIRECT_MCP_SERVERS.items():
        if not _env_bool(config["enabled_env"]):
            continue
        servers.append({
            "name": name,
            "endpoint": os.getenv(config["url_env"], "").strip() or config["default_url"],
            "token": os.getenv(config["key_env"], "").strip(),
            "requires_token": False,
            "provider_hint": config["provider"],
            "allowed_tools": config.get("allowed_tools"),
            "query": os.getenv(config["query_env"], "").strip() or config["default_query"],
        })
    return servers


def mcp_status() -> dict[str, Any]:
    """Return safe, non-secret MCP configuration status for health endpoints."""
    enabled = _env_bool("JOBS_MCP_ENABLED", False)
    servers = _configured_mcp_servers()
    token_set = bool(os.getenv("JOBS_MCP_API_KEY", "").strip())
    valid_servers = [
        server for server in servers
        if _valid_https_endpoint(server["endpoint"])
        and (not server["requires_token"] or bool(server["token"]))
    ]
    valid_endpoint = any(
        _valid_https_endpoint(server["endpoint"]) for server in servers
    )
    return {
        "enabled": enabled,
        "configured": enabled and bool(valid_servers),
        "endpoint_configured": valid_endpoint,
        "authentication_configured": token_set,
        "providers": list(PROVIDERS.values()),
        "active_servers": len(valid_servers),
        "transport": "streamable-http",
    }


def _company_slugs(provider: str) -> list[str]:
    env_name = f"JOBS_MCP_{provider.upper()}_COMPANY_SLUGS"
    raw = os.getenv(env_name, "")
    return list(dict.fromkeys(part.strip() for part in raw.split(",") if part.strip()))[:10]


def _tool_provider(tool: Any) -> str | None:
    name = str(getattr(tool, "name", "") or "").lower()
    title = str(getattr(tool, "title", "") or "").lower()
    description = str(getattr(tool, "description", "") or "").lower()
    for provider in sorted(PROVIDERS, key=len, reverse=True):
        if provider in name or provider in title or provider in description:
            return provider
    return None


def _tool_schema(tool: Any) -> dict[str, Any]:
    schema = getattr(tool, "inputSchema", None) or getattr(tool, "input_schema", None) or {}
    return schema if isinstance(schema, dict) else {}


def _tool_is_allowed(
    tool: Any,
    provider: str,
    allowed_tools: set[str] | None = None,
) -> bool:
    """Apply a read-only tool policy; discovery metadata is never authorization."""
    name = str(getattr(tool, "name", "") or "").strip()
    if not name or provider not in PROVIDERS:
        return False

    # Deployments may pin exact server tool names after reviewing the provider catalog.
    tokens = {part for part in re.split(r"[^a-z0-9]+", name.lower()) if part}
    # The exact allowlist narrows discovery; it can never override write-action bans.
    if tokens.intersection({
        "delete", "remove", "create", "update", "apply", "application",
        "save", "track", "submit", "send", "write", "edit", "purchase",
    }):
        return False

    deployment_allowlist = {
        item.strip() for item in os.getenv("JOBS_MCP_ALLOWED_TOOLS", "").split(",")
        if item.strip()
    }
    configured = allowed_tools if allowed_tools is not None else deployment_allowlist
    if allowed_tools is not None and deployment_allowlist and name not in deployment_allowlist:
        return False
    if configured:
        if name not in configured:
            return False
    elif not tokens.intersection({"search", "list", "jobs", "postings"}):
        return False

    annotations = getattr(tool, "annotations", None)
    read_only_hint = None
    if isinstance(annotations, dict):
        read_only_hint = annotations.get("readOnlyHint")
        if annotations.get("destructiveHint") is True:
            return False
    elif annotations is not None:
        read_only_hint = getattr(annotations, "readOnlyHint", None)
        if getattr(annotations, "destructiveHint", None) is True:
            return False

    if read_only_hint is False:
        return False
    # An unannotated tool must be explicitly pinned by an operator-reviewed
    # exact allowlist. Name heuristics alone are not proof of read-only behavior.
    if read_only_hint is not True and name not in configured:
        return False

    schema = _tool_schema(tool)
    if schema and schema.get("type", "object") != "object":
        return False
    return True


def _build_tool_arguments(
    tool: Any,
    provider: str,
    query: str,
    location: str,
    slug: str | None,
    result_limit: int | None = None,
) -> dict[str, Any] | None:
    """Build type-compatible arguments only from advertised, bounded schema fields."""
    schema = _tool_schema(tool)
    properties = schema.get("properties") or {}
    required = schema.get("required") or []
    if not isinstance(properties, dict) or not isinstance(required, list):
        return None

    args: dict[str, Any] = {}
    for raw_key, definition in properties.items():
        if not isinstance(definition, dict):
            continue
        key = str(raw_key).lower()
        value = None
        if any(part in key for part in QUERY_KEYS) and definition.get("type") in (None, "string"):
            value = query[:500]
        elif any(part in key for part in LOCATION_KEYS) and definition.get("type") in (None, "string"):
            value = location[:200]
        elif any(part in key for part in LIMIT_KEYS) and definition.get("type") in (None, "integer", "number"):
            if result_limit is None:
                try:
                    result_limit = int(os.getenv("JOBS_MCP_RESULT_LIMIT", "50"))
                except (TypeError, ValueError):
                    result_limit = 50
            value = max(1, min(result_limit, 100))
        elif key in {"page", "offset"} and definition.get("type") in (None, "integer", "number"):
            value = 1 if key == "page" else 0
        elif slug and any(part in key for part in BOARD_KEYS) and definition.get("type") in (None, "string"):
            value = slug[:200]
        if value is not None:
            if isinstance(value, str) and not value and raw_key not in required:
                continue
            if isinstance(value, (int, float)):
                minimum = definition.get("minimum")
                maximum = definition.get("maximum")
                if isinstance(minimum, (int, float)):
                    value = max(value, minimum)
                if isinstance(maximum, (int, float)):
                    value = min(value, maximum)
            enum = definition.get("enum")
            if isinstance(enum, list) and value not in enum:
                return None
            args[raw_key] = value

    if any(not isinstance(key, str) or key not in args for key in required):
        return None
    if provider in BOARD_PROVIDERS and slug is None and any(
        any(part in str(key).lower() for part in BOARD_KEYS) for key in required
    ):
        return None
    return args


def _decode_payload(value: Any) -> Any:
    if isinstance(value, (dict, list)):
        return value
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return None
        try:
            return json.loads(stripped)
        except (TypeError, ValueError):
            return None
    return None


def _records_from_payload(payload: Any) -> list[dict[str, Any]]:
    """Unwrap common MCP/API envelopes without treating arbitrary text as jobs."""
    payload = _decode_payload(payload)
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    if not isinstance(payload, dict):
        return []
    for key in ("jobs", "postings", "results", "listings", "data", "items"):
        value = payload.get(key)
        if isinstance(value, list):
            return [item for item in value if isinstance(item, dict)]
        if isinstance(value, dict):
            nested = _records_from_payload(value)
            if nested:
                return nested
    if any(key in payload for key in ("title", "job_title", "position", "text")):
        return [payload]
    return []


def _present_of_ai_text_records(text: str) -> list[dict[str, Any]]:
    """Parse Present of AI's plain-text search output while keeping its page URL."""
    lines = text.splitlines()
    records: list[dict[str, Any]] = []
    for index, line in enumerate(lines):
        numbered = re.match(r"^\s*\d+\.\s+(.+?)\s*$", line)
        if not numbered:
            continue
        label = numbered.group(1).strip()
        location_match = re.match(r"^(.*?)\s+\(([^()]*)\)\s*$", label)
        location = location_match.group(2).strip() if location_match else ""
        role_company = location_match.group(1).strip() if location_match else label
        if " at " not in role_company:
            continue
        title, company = (part.strip() for part in role_company.rsplit(" at ", 1))
        if not title or not company:
            continue

        listing_url = ""
        for following_line in lines[index + 1:]:
            if re.match(r"^\s*\d+\.\s+", following_line):
                break
            match = re.search(r"https?://\S+", following_line)
            if not match:
                continue
            candidate = match.group(0).rstrip(".,)")
            parsed = urlparse(candidate)
            if parsed.scheme == "https" and parsed.hostname in {
                "presentofai.com", "www.presentofai.com",
            } and parsed.path.startswith("/jobs/"):
                listing_url = candidate
                break
        if listing_url:
            records.append({
                "title": title,
                "company": company,
                "location": location,
                "page_url": listing_url,
            })
    return records


def _first(item: dict[str, Any], *keys: str, default: Any = "") -> Any:
    for key in keys:
        value = item.get(key)
        if value not in (None, ""):
            return value
    return default


def _clean_text(value: Any, limit: int = 4000) -> str:
    if isinstance(value, dict):
        value = value.get("name") or value.get("label") or value.get("value") or ""
    if isinstance(value, list):
        value = ", ".join(str(part) for part in value[:10])
    text = re.sub(r"<[^>]*>", " ", str(value or ""))
    return re.sub(r"\s+", " ", text).strip()[:limit]


def normalize_mcp_job(item: dict[str, Any], provider: str) -> dict[str, str] | None:
    """Convert provider-specific MCP records to A-JENT's standard job contract."""
    title = _clean_text(_first(item, "title", "job_title", "position", "text", "name"), 240)
    url = _clean_text(_first(
        item, "page_url", "canonical_url", "url", "job_url", "absolute_url", "hostedUrl",
        "application_url", "applicationLink", "apply_url", "link"
    ), 1000)
    if not title or not url:
        return None
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return None
    company = _clean_text(_first(
        item, "company", "company_name", "companyName", "employer", "organization"
    ), 200)
    location = _clean_text(_first(
        item, "location", "candidate_required_location", "location_name",
        "job_location", "city", "country", "region"
    ), 240)
    if not location and item.get("remote") is True:
        location = "Remote"
    description = _clean_text(_first(
        item, "description", "description_text", "descriptionPlain",
        "content", "jobDescription", "summary"
    ), 4000)
    posted_at = _clean_text(_first(
        item, "posted_at", "posted", "created_at", "published_at", "publishedAt",
        "publication_date", "pubDate", "updated_at", "date"
    ), 100)
    raw_id = _clean_text(_first(item, "id", "job_id", "posting_id", "slug", "guid"), 200)
    stable_id = raw_id or hashlib.sha256(url.encode("utf-8")).hexdigest()[:20]
    return {
        "id": f"mcp_{provider}_{stable_id}",
        "title": title,
        "company": company,
        "url": url,
        "location": location,
        "description": description,
        "source": PROVIDERS[provider] + " (MCP)",
        "posted_at": posted_at,
    }


def _result_records(result: Any, provider: str | None = None) -> list[dict[str, Any]]:
    structured = getattr(result, "structuredContent", None) or getattr(result, "structured_content", None)
    records = _records_from_payload(structured)
    if records:
        return records
    records = []
    for block in getattr(result, "content", []) or []:
        if getattr(block, "type", "") == "text":
            text = str(getattr(block, "text", "") or "")
            records.extend(_records_from_payload(text))
            if provider == "present_of_ai":
                records.extend(_present_of_ai_text_records(text))
    return records


async def _query_mcp_server(
    endpoint: str,
    token: str,
    query: str,
    location: str,
    provider_hint: str | None = None,
    allowed_tools: set[str] | None = None,
    result_limit: int | None = None,
) -> tuple[list[dict[str, str]], dict[str, int]]:
    # Imported lazily so installations without MCP configured can still run.
    from mcp import ClientSession
    from mcp.client.streamable_http import streamablehttp_client

    if result_limit is None:
        try:
            result_limit = int(os.getenv("JOBS_MCP_RESULT_LIMIT", "50"))
        except (TypeError, ValueError):
            result_limit = 50
    result_limit = max(1, min(result_limit, 100))
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    async with streamablehttp_client(
        endpoint,
        headers=headers,
        timeout=30,
        sse_read_timeout=60,
    ) as (read_stream, write_stream, _get_session_id):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            listed = await session.list_tools()
            tools = list(getattr(listed, "tools", []) or [])
            chosen: dict[str, Any] = {}
            for tool in tools:
                provider = provider_hint or _tool_provider(tool)
                name = str(getattr(tool, "name", "") or "").lower()
                if (
                    not provider
                    or not _tool_is_allowed(tool, provider, allowed_tools)
                ):
                    continue
                current = chosen.get(provider)
                if current is None or ("search" in name and "search" not in str(getattr(current, "name", "")).lower()):
                    chosen[provider] = tool

            if not chosen:
                raise MCPDiscoveryError("no_approved_read_only_job_tools")

            jobs: list[dict[str, str]] = []
            counts = {name: 0 for name in PROVIDERS.values()}
            attempted_queries = 0
            successful_queries = 0
            failed_queries = 0
            for provider, tool in chosen.items():
                slugs = _company_slugs(provider) if provider in BOARD_PROVIDERS else [None]
                if provider in BOARD_PROVIDERS and not slugs:
                    continue
                for slug in slugs:
                    arguments = _build_tool_arguments(
                        tool, provider, query, location, slug, result_limit
                    )
                    if arguments is None:
                        log.info("Skipping MCP job tool with unsupported required arguments: %s", getattr(tool, "name", "unknown"))
                        continue
                    attempted_queries += 1
                    try:
                        result = await session.call_tool(str(tool.name), arguments)
                        if getattr(result, "isError", False):
                            failed_queries += 1
                            log.warning("MCP job tool returned an error: %s", tool.name)
                            continue
                        successful_queries += 1
                        for record in _result_records(result, provider)[:result_limit]:
                            normalized = normalize_mcp_job(record, provider)
                            if normalized:
                                jobs.append(normalized)
                                counts[PROVIDERS[provider]] += 1
                                if counts[PROVIDERS[provider]] >= result_limit:
                                    break
                    except Exception as exc:
                        log.warning("MCP job tool failed (%s): %s", tool.name, type(exc).__name__)
                        failed_queries += 1
            if attempted_queries == 0:
                raise MCPDiscoveryError("no_supported_job_search_arguments")
            if failed_queries == attempted_queries and successful_queries == 0:
                raise MCPDiscoveryError("mcp_job_search_failed")
            return jobs, counts


async def _query_mcp_servers(
    servers: list[dict[str, Any]],
    query: str,
    location: str,
    result_limit: int,
) -> tuple[list[dict[str, str]], dict[str, int]]:
    requests = []
    for server in servers:
        source_query = server["query"] or query
        requests.append(_query_mcp_server(
            server["endpoint"],
            server["token"],
            source_query,
            location,
            provider_hint=server["provider_hint"],
            allowed_tools=server["allowed_tools"],
            result_limit=result_limit,
        ))

    results = await asyncio.gather(*requests, return_exceptions=True)
    counts = {name: 0 for name in PROVIDERS.values()}
    jobs: list[dict[str, str]] = []
    seen_urls: set[str] = set()
    successes = 0
    connection_failures = 0
    for server, result in zip(servers, results):
        if isinstance(result, BaseException):
            if not isinstance(result, Exception):
                raise result
            log.warning(
                "MCP job source %s failed: %s",
                server["name"],
                type(result).__name__,
            )
            if not isinstance(result, MCPDiscoveryError):
                connection_failures += 1
            continue
        source_jobs, _source_counts = result
        successes += 1
        for job in source_jobs:
            canonical_url = job["url"].rstrip("/").casefold()
            if canonical_url in seen_urls:
                continue
            seen_urls.add(canonical_url)
            jobs.append(job)
            source = job["source"].removesuffix(" (MCP)")
            if source in counts:
                counts[source] += 1
            if len(jobs) >= 500:
                break

    if not successes:
        code = "mcp_connection_failed" if connection_failures else "mcp_job_search_failed"
        raise MCPDiscoveryError(code)
    return jobs, counts


def fetch_mcp_jobs() -> tuple[list[dict[str, str]], dict[str, int]]:
    """Fetch jobs or raise an explicit operational error for configured MCP failures."""
    status = mcp_status()
    if not status["enabled"]:
        return [], {}
    if not status["configured"]:
        raise MCPDiscoveryError("mcp_not_configured")

    configured_servers = _configured_mcp_servers()
    for server in configured_servers:
        if not _valid_https_endpoint(server["endpoint"]) or (
            server["requires_token"] and not server["token"]
        ):
            log.warning("Skipping misconfigured MCP job source: %s", server["name"])
    servers = [
        server for server in configured_servers
        if _valid_https_endpoint(server["endpoint"])
        and (not server["requires_token"] or bool(server["token"]))
    ]
    if not servers:
        raise MCPDiscoveryError("mcp_not_configured")
    query = os.getenv("JOBS_MCP_QUERY", "software engineer").strip() or "software engineer"
    location = os.getenv("JOBS_MCP_LOCATION", "India").strip() or "India"
    try:
        try:
            result_limit = int(os.getenv("JOBS_MCP_RESULT_LIMIT", "50"))
        except (TypeError, ValueError):
            result_limit = 50
        return asyncio.run(_query_mcp_servers(servers, query, location, result_limit))
    except MCPDiscoveryError:
        raise
    except Exception as exc:
        log.warning("MCP job discovery connection failed: %s", type(exc).__name__)
        raise MCPDiscoveryError("mcp_connection_failed") from exc
