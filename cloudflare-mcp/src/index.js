const MCP_PATH = "/mcp";
const SUPPORTED_PROTOCOLS = new Set([
  "2025-03-26",
  "2025-06-18",
  "2025-11-25",
  "2026-07-28",
]);

const TOOL_DEFINITIONS = [
  {
    name: "search_greenhouse_jobs",
    description: "Search publicly published jobs on a Greenhouse company board. Read-only; requires the company's Greenhouse board token/slug.",
    inputSchema: {
      type: "object",
      properties: {
        company_slug: { type: "string", description: "Greenhouse board token from boards.greenhouse.io/{token}" },
        query: { type: "string", description: "Job title or keyword query" },
        location: { type: "string", description: "Preferred location; use Any for no location filter" },
        limit: { type: "integer", minimum: 1, maximum: 100, default: 50 },
      },
      required: ["company_slug", "query", "location", "limit"],
    },
    annotations: { readOnlyHint: true, destructiveHint: false, idempotentHint: true, openWorldHint: true },
  },
  {
    name: "search_lever_jobs",
    description: "Search publicly published jobs on a Lever company board. Read-only; requires the company's Lever site name.",
    inputSchema: {
      type: "object",
      properties: {
        company_slug: { type: "string", description: "Lever site name from jobs.lever.co/{site}" },
        query: { type: "string", description: "Job title or keyword query" },
        location: { type: "string", description: "Preferred location; use Any for no location filter" },
        limit: { type: "integer", minimum: 1, maximum: 100, default: 50 },
      },
      required: ["company_slug", "query", "location", "limit"],
    },
    annotations: { readOnlyHint: true, destructiveHint: false, idempotentHint: true, openWorldHint: true },
  },
  {
    name: "search_ashby_jobs",
    description: "Search publicly published jobs on an Ashby company board. Read-only; requires the company's Ashby job-board name.",
    inputSchema: {
      type: "object",
      properties: {
        company_slug: { type: "string", description: "Ashby job board name from jobs.ashbyhq.com/{name}" },
        query: { type: "string", description: "Job title or keyword query" },
        location: { type: "string", description: "Preferred location; use Any for no location filter" },
        limit: { type: "integer", minimum: 1, maximum: 100, default: 50 },
      },
      required: ["company_slug", "query", "location", "limit"],
    },
    annotations: { readOnlyHint: true, destructiveHint: false, idempotentHint: true, openWorldHint: true },
  },
  {
    name: "search_arbeitnow_jobs",
    description: "Search public jobs from Arbeitnow. Read-only; listings link to their canonical job pages.",
    inputSchema: {
      type: "object",
      properties: {
        query: { type: "string", description: "Job title or keyword query" },
        location: { type: "string", description: "Preferred location; use Any for no location filter" },
        limit: { type: "integer", minimum: 1, maximum: 100, default: 50 },
      },
      required: ["query", "location", "limit"],
    },
    annotations: { readOnlyHint: true, destructiveHint: false, idempotentHint: true, openWorldHint: true },
  },
  {
    name: "search_remoteok_jobs",
    description: "Search public remote jobs from Remote OK. Read-only; listings link to Remote OK job pages.",
    inputSchema: {
      type: "object",
      properties: {
        query: { type: "string", description: "Job title or keyword query" },
        location: { type: "string", description: "Preferred location; use Any for no location filter" },
        limit: { type: "integer", minimum: 1, maximum: 100, default: 50 },
      },
      required: ["query", "location", "limit"],
    },
    annotations: { readOnlyHint: true, destructiveHint: false, idempotentHint: true, openWorldHint: true },
  },
  {
    name: "search_jobicy_jobs",
    description: "Search public remote job listings from Jobicy. Read-only; listings link to Jobicy's canonical job pages.",
    inputSchema: {
      type: "object",
      properties: {
        query: { type: "string", description: "Job title or keyword query" },
        location: { type: "string", description: "Preferred location; use Any for no location filter" },
        limit: { type: "integer", minimum: 1, maximum: 100, default: 50 },
      },
      required: ["query", "location", "limit"],
    },
    annotations: { readOnlyHint: true, destructiveHint: false, idempotentHint: true, openWorldHint: true },
  },
  {
    name: "search_hacker_news_jobs",
    description: "Search public listings in Hacker News Who's Hiring threads. Read-only; links point to the original comment.",
    inputSchema: {
      type: "object",
      properties: {
        query: { type: "string", description: "Job title or keyword query" },
        location: { type: "string", description: "Preferred location; use Any for no location filter" },
        limit: { type: "integer", minimum: 1, maximum: 100, default: 50 },
      },
      required: ["query", "location", "limit"],
    },
    annotations: { readOnlyHint: true, destructiveHint: false, idempotentHint: true, openWorldHint: true },
  },
  {
    name: "search_artificial_intelligence_jobs",
    description: "Search public AI and machine-learning jobs from Artificial Intelligence Jobs. Read-only; listings link to canonical job pages.",
    inputSchema: {
      type: "object",
      properties: {
        query: { type: "string", description: "Job title or keyword query" },
        location: { type: "string", description: "Preferred location; use Any for no location filter" },
        limit: { type: "integer", minimum: 1, maximum: 100, default: 50 },
      },
      required: ["query", "location", "limit"],
    },
    annotations: { readOnlyHint: true, destructiveHint: false, idempotentHint: true, openWorldHint: true },
  },
];

const json = (body, status = 200, extraHeaders = {}) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json; charset=utf-8", ...extraHeaders },
  });

function safeEqual(a, b) {
  const left = new TextEncoder().encode(String(a || ""));
  const right = new TextEncoder().encode(String(b || ""));
  let diff = left.length ^ right.length;
  const length = Math.max(left.length, right.length);
  for (let i = 0; i < length; i += 1) {
    diff |= (left[i] || 0) ^ (right[i] || 0);
  }
  return diff === 0;
}

function validSlug(value) {
  return typeof value === "string" &&
    /^[a-z0-9][a-z0-9-]{0,99}$/i.test(value);
}

function plainText(value, max = 12000) {
  return String(value || "")
    .replace(/<script\b[^>]*>[\s\S]*?<\/script>/gi, " ")
    .replace(/<style\b[^>]*>[\s\S]*?<\/style>/gi, " ")
    .replace(/<[^>]+>/g, " ")
    .replace(/&nbsp;/gi, " ")
    .replace(/&amp;/gi, "&")
    .replace(/&lt;/gi, "<")
    .replace(/&gt;/gi, ">")
    .replace(/&quot;/gi, '"')
    .replace(/&#39;/gi, "'")
    .replace(/\s+/g, " ")
    .trim()
    .slice(0, max);
}

function asIsoDate(value) {
  if (value === null || value === undefined || value === "") return "";
  if (typeof value === "number" || /^\d{10,13}$/.test(String(value))) {
    const number = Number(value);
    const millis = number < 1e12 ? number * 1000 : number;
    const date = new Date(millis);
    return Number.isNaN(date.getTime()) ? "" : date.toISOString();
  }
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? String(value).slice(0, 100) : date.toISOString();
}

function normalizeJob(source, item, companySlug) {
  if (source === "greenhouse") {
    return {
      id: String(item.id || item.internal_job_id || ""),
      title: plainText(item.title, 240),
      company: plainText(item.company || companySlug, 200),
      url: String(item.absolute_url || ""),
      location: plainText(item.location?.name || item.location || "", 240),
      description: plainText(item.content || item.description || ""),
      posted_at: asIsoDate(item.updated_at || item.created_at),
      source: "Greenhouse",
    };
  }
  if (source === "lever") {
    const categories = item.categories || {};
    return {
      id: String(item.id || ""),
      title: plainText(item.text || item.title, 240),
      company: plainText(item.company || companySlug, 200),
      url: String(item.hostedUrl || item.applyUrl || ""),
      location: plainText(categories.location || item.location || "", 240),
      description: plainText(item.descriptionPlain || item.description || item.lists?.map(x => x.text).join(" ") || ""),
      posted_at: asIsoDate(item.createdAt || item.updatedAt),
      source: "Lever",
    };
  }
  if (source === "arbeitnow") {
    return {
      id: String(item.slug || item.id || item.url || ""),
      title: plainText(item.title, 240),
      company: plainText(item.company_name || item.company || "", 200),
      url: String(item.url || item.apply_url || ""),
      location: plainText(item.location || "", 240),
      description: plainText(item.description || ""),
      posted_at: asIsoDate(item.created_at || item.updated_at),
      source: "Arbeitnow",
    };
  }
  if (source === "remoteok") {
    return {
      id: String(item.id || item.slug || item.url || ""),
      title: plainText(item.position || item.title, 240),
      company: plainText(item.company || item.company_name || "", 200),
      url: String(item.url || ""),
      location: plainText(item.location || "Remote", 240),
      description: plainText(item.description || ""),
      posted_at: asIsoDate(item.date || item.posted_at),
      source: "RemoteOK",
    };
  }
  if (source === "jobicy") {
    return {
      id: String(item.id || item.jobId || item.url || ""),
      title: plainText(item.jobTitle || item.title, 240),
      company: plainText(item.companyName || item.company || "", 200),
      url: String(item.url || item.applicationLink || ""),
      location: plainText(item.jobGeo || item.location || "Remote", 240),
      description: plainText(item.jobExcerpt || item.jobDescription || item.description || ""),
      posted_at: asIsoDate(item.pubDate || item.publishedAt),
      source: "Jobicy",
    };
  }
  if (source === "hacker_news") {
    const description = plainText(item.text || item.comment || "");
    const fields = description.split(/\s+\|\s+/);
    const company = fields[0] || "See Hacker News post";
    const title = fields.length > 1 ? fields.slice(1, 3).join(" | ") : description;
    const location = /\b(remote|worldwide|anywhere)\b/i.test(description)
      ? "Remote"
      : (/\bindia\b/i.test(description) ? "India" : "");
    return {
      id: String(item.id || item.objectID || ""),
      title: plainText(title, 240),
      company: plainText(company, 200),
      url: `https://news.ycombinator.com/item?id=${encodeURIComponent(String(item.id || item.objectID || ""))}`,
      location,
      description,
      posted_at: asIsoDate(item.created_at || item.createdAt),
      source: "Hacker News Who's Hiring",
    };
  }
  if (source === "artificial_intelligence") {
    return {
      id: String(item.id || item.slug || item.url || ""),
      title: plainText(item.title, 240),
      company: plainText(item.company || item.company_name || "", 200),
      url: String(item.url || item.apply_url || ""),
      location: plainText(item.location || (item.remote ? "Remote" : ""), 240),
      description: plainText(item.description || item.summary || ""),
      posted_at: asIsoDate(item.posted || item.posted_at || item.created_at),
      source: "Artificial Intelligence Jobs",
    };
  }
  const locations = [
    item.location,
    ...(Array.isArray(item.secondaryLocations) ? item.secondaryLocations.map(x => x?.location) : []),
  ].filter(Boolean).join(", ");
  return {
    id: String(item.id || item.jobId || ""),
    title: plainText(item.title, 240),
    company: plainText(item.company || item.organization || companySlug, 200),
    url: String(item.jobUrl || item.applyUrl || ""),
    location: plainText(locations, 240),
    description: plainText(item.descriptionPlain || item.descriptionHtml || item.description || ""),
    posted_at: asIsoDate(item.publishedAt || item.updatedAt),
    source: "Ashby",
  };
}

function matches(job, query, location) {
  const haystack = `${job.title} ${job.description} ${job.location} ${job.company}`.toLowerCase();
  const terms = String(query || "").toLowerCase().split(/\s+/).filter(Boolean);
  if (terms.length && !terms.every(term => haystack.includes(term))) return false;
  const wanted = String(location || "").trim().toLowerCase();
  if (!wanted || wanted === "any" || wanted === "all") return true;
  const actual = String(job.location || "").toLowerCase();
  return actual.includes(wanted) || /\bremote\b/.test(actual);
}

async function fetchJson(url) {
  const response = await fetch(url, {
    method: "GET",
    headers: { accept: "application/json", "user-agent": "A-JENT-public-job-discovery/1.0" },
    signal: AbortSignal.timeout(12000),
    cf: { cacheTtl: 120, cacheEverything: true },
  });
  if (!response.ok) {
    const error = new Error(`Upstream returned HTTP ${response.status}`);
    error.status = response.status;
    throw error;
  }
  return response.json();
}

async function loadProviderJobs(provider, slug, query, location) {
  if (provider === "jobicy") {
    const data = await fetchJson("https://jobicy.com/api/v2/remote-jobs");
    return Array.isArray(data.jobs) ? data.jobs.map(item => normalizeJob("jobicy", item, "")) : [];
  }
  if (provider === "hacker_news") {
    const searchUrl = new URL("https://hn.algolia.com/api/v1/search_by_date");
    searchUrl.searchParams.set("tags", "story,author_whoishiring");
    searchUrl.searchParams.set("query", "Who is hiring");
    searchUrl.searchParams.set("hitsPerPage", "1");
    const search = await fetchJson(searchUrl);
    const storyId = String(search.hits?.[0]?.objectID || "");
    if (!/^\d+$/.test(storyId)) return [];
    const thread = await fetchJson(`https://hn.algolia.com/api/v1/items/${storyId}`);
    return Array.isArray(thread.children)
      ? thread.children.filter(item =>
        item && /^\d+$/.test(String(item.id || "")) && (item.text || item.comment)
      ).slice(0, 300)
        .map(item => normalizeJob("hacker_news", item, ""))
      : [];
  }
  if (provider === "arbeitnow") {
    const data = await fetchJson("https://www.arbeitnow.com/api/job-board-api?page=1");
    return Array.isArray(data.data) ? data.data.map(item => normalizeJob("arbeitnow", item, "")) : [];
  }
  if (provider === "remoteok") {
    const data = await fetchJson("https://remoteok.com/api");
    return Array.isArray(data)
      ? data.filter(item => item && (item.id || item.url)).map(item => normalizeJob("remoteok", item, ""))
      : [];
  }
  if (provider === "artificial_intelligence") {
    const url = new URL("https://artificialintelligencejobs.co/api/jobs");
    url.searchParams.set("limit", "100");
    url.searchParams.set("offset", "0");
    if (query) url.searchParams.set("q", query);
    if (location && location.toLowerCase() !== "any") url.searchParams.set("city", location);
    const data = await fetchJson(url);
    return Array.isArray(data.jobs)
      ? data.jobs.map(item => normalizeJob("artificial_intelligence", item, ""))
      : [];
  }
  const encoded = encodeURIComponent(slug);
  if (provider === "greenhouse") {
    const data = await fetchJson(`https://boards-api.greenhouse.io/v1/boards/${encoded}/jobs?content=true`);
    return Array.isArray(data.jobs) ? data.jobs.map(item => normalizeJob("greenhouse", item, slug)) : [];
  }
  if (provider === "lever") {
    let data;
    try {
      data = await fetchJson(`https://api.lever.co/v0/postings/${encoded}?mode=json`);
    } catch (error) {
      if (error.status !== 404) throw error;
      data = await fetchJson(`https://api.eu.lever.co/v0/postings/${encoded}?mode=json`);
    }
    return Array.isArray(data) ? data.map(item => normalizeJob("lever", item, slug)) : [];
  }
  const data = await fetchJson(`https://api.ashbyhq.com/posting-api/job-board/${encoded}?includeCompensation=true`);
  const jobs = Array.isArray(data.jobs) ? data.jobs : [];
  return jobs
    .filter(item => item.isListed !== false)
    .map(item => normalizeJob("ashby", item, slug));
}

async function callTool(name, args) {
  const provider = name.replace(/^search_/, "").replace(/_jobs$/, "");
  const publicProviders = ["arbeitnow", "remoteok", "jobicy", "hacker_news", "artificial_intelligence"];
  if (!["greenhouse", "lever", "ashby", ...publicProviders].includes(provider)) {
    throw new Error("Unknown tool");
  }
  const slug = args?.company_slug;
  if (!publicProviders.includes(provider) && !validSlug(slug)) {
    throw new Error("company_slug must contain only letters, numbers, and hyphens");
  }
  const query = typeof args.query === "string" ? args.query.slice(0, 200) : "";
  const location = typeof args.location === "string" ? args.location.slice(0, 120) : "Any";
  const limit = Math.max(1, Math.min(Number.isInteger(args.limit) ? args.limit : 50, 100));
  const jobs = await loadProviderJobs(provider, slug, query, location);
  const filtered = jobs.filter(job =>
    job.title && job.url && /^https?:\/\//i.test(job.url) && matches(job, query, location)
  );
  filtered.sort((a, b) => (Date.parse(b.posted_at) || 0) - (Date.parse(a.posted_at) || 0));
  return {
    provider,
    ...(slug ? { company_slug: slug } : {}),
    query,
    location,
    count: Math.min(filtered.length, limit),
    jobs: filtered.slice(0, limit),
  };
}

function mcpResult(id, result, protocolVersion) {
  const headers = protocolVersion ? { "MCP-Protocol-Version": protocolVersion } : {};
  return json({ jsonrpc: "2.0", id, result }, 200, headers);
}

async function handleRpc(payload, env, protocolVersion) {
  if (!payload || payload.jsonrpc !== "2.0" || typeof payload.method !== "string") {
    return json({ jsonrpc: "2.0", id: payload?.id ?? null, error: { code: -32600, message: "Invalid Request" } }, 400);
  }
  const { id, method, params = {} } = payload;
  const hasId = Object.prototype.hasOwnProperty.call(payload, "id");
  if (method === "notifications/initialized" || method === "notifications/cancelled") {
    return null;
  }
  if (method === "initialize") {
    const requested = params.protocolVersion;
    if (!SUPPORTED_PROTOCOLS.has(requested)) {
      return json({
        jsonrpc: "2.0", id,
        error: { code: -32602, message: "Unsupported protocol version", data: { supported: [...SUPPORTED_PROTOCOLS] } },
      }, 400);
    }
    return mcpResult(id, {
      protocolVersion: requested,
      capabilities: { tools: { listChanged: false } },
      serverInfo: { name: "a-jent-public-jobs", version: "1.0.0" },
      instructions: "Read-only public job discovery for Greenhouse, Lever, Ashby, Arbeitnow, Remote OK, Jobicy, Hacker News Who's Hiring, and Artificial Intelligence Jobs. No applications are submitted.",
    }, requested);
  }
  if (!hasId) return null;
  if (method === "ping") return mcpResult(id, {}, protocolVersion);
  if (method === "tools/list") return mcpResult(id, { tools: TOOL_DEFINITIONS }, protocolVersion);
  if (method === "tools/call") {
    const name = params.name;
    const tool = TOOL_DEFINITIONS.find(item => item.name === name);
    if (!tool) {
      return mcpResult(id, { content: [{ type: "text", text: "Unknown tool" }], isError: true }, protocolVersion);
    }
    try {
      const output = await callTool(name, params.arguments || {});
      return mcpResult(id, {
        content: [{ type: "text", text: JSON.stringify(output) }],
        isError: false,
      }, protocolVersion);
    } catch (error) {
      const message = error?.status
        ? `Provider request failed with HTTP ${error.status}`
        : (error instanceof Error ? error.message : "Provider request failed");
      return mcpResult(id, {
        content: [{ type: "text", text: message }],
        isError: true,
      }, protocolVersion);
    }
  }
  return json({ jsonrpc: "2.0", id, error: { code: -32601, message: "Method not found" } }, 404);
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.pathname === "/health" && request.method === "GET") {
      return json({
        status: "ok",
        server: "a-jent-public-jobs",
        providers: ["greenhouse", "lever", "ashby", "arbeitnow", "remoteok", "jobicy", "hacker_news", "artificial_intelligence"],
        read_only: true,
      });
    }
    if (url.pathname !== MCP_PATH) return json({ error: "Not found" }, 404);
    if (request.method === "OPTIONS") {
      const origin = request.headers.get("origin");
      if (origin && env.ALLOWED_ORIGIN && origin === env.ALLOWED_ORIGIN) {
        return new Response(null, {
          status: 204,
          headers: {
            "access-control-allow-origin": origin,
            "access-control-allow-methods": "POST, OPTIONS",
            "access-control-allow-headers": "authorization, content-type, mcp-protocol-version",
            "access-control-max-age": "600",
            vary: "Origin",
          },
        });
      }
      return new Response(null, { status: 403 });
    }
    if (request.method !== "POST") {
      return json({ error: "Use POST for MCP Streamable HTTP requests" }, 405, { allow: "POST, OPTIONS" });
    }
    const origin = request.headers.get("origin");
    if (origin && (!env.ALLOWED_ORIGIN || origin !== env.ALLOWED_ORIGIN)) {
      return json({ error: "Origin not allowed" }, 403);
    }
    const expected = env.A_JENT_MCP_TOKEN;
    if (!expected) return json({ error: "MCP authentication is not configured" }, 503);
    const authorization = request.headers.get("authorization") || "";
    const supplied = authorization.startsWith("Bearer ") ? authorization.slice(7).trim() : "";
    if (!safeEqual(supplied, expected)) return json({ error: "Unauthorized" }, 401);
    const contentType = request.headers.get("content-type") || "";
    const accept = request.headers.get("accept") || "";
    if (!contentType.toLowerCase().includes("application/json") ||
        (!accept.includes("application/json") && !accept.includes("text/event-stream"))) {
      return json({ error: "MCP clients must send JSON and accept application/json or text/event-stream" }, 406);
    }
    const length = Number(request.headers.get("content-length") || 0);
    if (length > 65536) return json({ error: "Request body too large" }, 413);
    let payload;
    try {
      payload = await request.json();
    } catch {
      return json({ jsonrpc: "2.0", id: null, error: { code: -32700, message: "Parse error" } }, 400);
    }
    const protocolVersion = request.headers.get("mcp-protocol-version");
    if (payload?.method !== "initialize" && (!protocolVersion || !SUPPORTED_PROTOCOLS.has(protocolVersion))) {
      return json({ error: "A supported MCP-Protocol-Version header is required after initialization" }, 400);
    }
    const response = await handleRpc(payload, env, protocolVersion);
    if (!response) return new Response(null, { status: 202, headers: protocolVersion ? { "MCP-Protocol-Version": protocolVersion } : {} });
    if (origin && env.ALLOWED_ORIGIN) {
      const headers = new Headers(response.headers);
      headers.set("access-control-allow-origin", origin);
      headers.set("vary", "Origin");
      return new Response(response.body, { status: response.status, headers });
    }
    return response;
  },
};
