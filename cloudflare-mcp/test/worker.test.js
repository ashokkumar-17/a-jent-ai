import test from "node:test";
import assert from "node:assert/strict";
import worker from "../src/index.js";

const token = "test-secret-token";

function rpcRequest(body, auth = `Bearer ${token}`) {
  return new Request("https://worker.example/mcp", {
    method: "POST",
    headers: {
      authorization: auth,
      "content-type": "application/json",
      accept: "application/json, text/event-stream",
      "mcp-protocol-version": "2025-06-18",
    },
    body: JSON.stringify(body),
  });
}

test("health endpoint reports only non-secret capabilities", async () => {
  const response = await worker.fetch(new Request("https://worker.example/health"), {});
  assert.equal(response.status, 200);
  const body = await response.json();
  assert.equal(body.status, "ok");
  assert.deepEqual(body.providers, [
    "greenhouse", "lever", "ashby", "arbeitnow", "remoteok", "jobicy", "hacker_news", "artificial_intelligence",
  ]);
  assert.equal(body.read_only, true);
});

test("MCP initialize negotiates the requested supported protocol", async () => {
  const response = await worker.fetch(rpcRequest({
    jsonrpc: "2.0", id: 1, method: "initialize",
    params: { protocolVersion: "2025-06-18", capabilities: {}, clientInfo: { name: "test", version: "1" } },
  }), { A_JENT_MCP_TOKEN: token });
  assert.equal(response.status, 200);
  const body = await response.json();
  assert.equal(body.result.protocolVersion, "2025-06-18");
  assert.equal(body.result.serverInfo.name, "a-jent-public-jobs");
});

test("tools/list exposes only reviewed read-only public job search tools", async () => {
  const response = await worker.fetch(rpcRequest({ jsonrpc: "2.0", id: 2, method: "tools/list" }), { A_JENT_MCP_TOKEN: token });
  const body = await response.json();
  assert.deepEqual(body.result.tools.map(tool => tool.name), [
    "search_greenhouse_jobs", "search_lever_jobs", "search_ashby_jobs",
    "search_arbeitnow_jobs", "search_remoteok_jobs", "search_jobicy_jobs",
    "search_hacker_news_jobs", "search_artificial_intelligence_jobs",
  ]);
  assert.ok(body.result.tools.every(tool => tool.annotations.readOnlyHint === true));
});

test("MCP endpoint rejects missing or incorrect bearer tokens", async () => {
  const response = await worker.fetch(rpcRequest({ jsonrpc: "2.0", id: 3, method: "tools/list" }, "Bearer wrong"), { A_JENT_MCP_TOKEN: token });
  assert.equal(response.status, 401);
});

test("Greenhouse tool returns normalized public job records", async t => {
  const originalFetch = globalThis.fetch;
  t.after(() => { globalThis.fetch = originalFetch; });
  globalThis.fetch = async url => {
    assert.match(String(url), /^https:\/\/boards-api\.greenhouse\.io\/v1\/boards\/example-company\/jobs/);
    return new Response(JSON.stringify({
      jobs: [{
        id: 123, title: "Software Engineer", absolute_url: "https://boards.greenhouse.io/example-company/jobs/123",
        location: { name: "India - Remote" }, content: "<p>Python and distributed systems</p>",
        updated_at: "2026-12-01T10:00:00Z",
      }],
    }), { status: 200, headers: { "content-type": "application/json" } });
  };
  const response = await worker.fetch(rpcRequest({
    jsonrpc: "2.0", id: 4, method: "tools/call",
    params: { name: "search_greenhouse_jobs", arguments: { company_slug: "example-company", query: "software engineer", location: "India", limit: 10 } },
  }), { A_JENT_MCP_TOKEN: token });
  const body = await response.json();
  assert.equal(body.result.isError, false);
  const output = JSON.parse(body.result.content[0].text);
  assert.equal(output.count, 1);
  assert.equal(output.jobs[0].title, "Software Engineer");
  assert.equal(output.jobs[0].source, "Greenhouse");
  assert.equal(output.jobs[0].location, "India - Remote");
});

test("provider slugs are validated before any outbound request", async t => {
  const originalFetch = globalThis.fetch;
  let called = false;
  t.after(() => { globalThis.fetch = originalFetch; });
  globalThis.fetch = async () => { called = true; throw new Error("must not fetch"); };
  const response = await worker.fetch(rpcRequest({
    jsonrpc: "2.0", id: 5, method: "tools/call",
    params: { name: "search_ashby_jobs", arguments: { company_slug: "../private", query: "engineer", location: "Any", limit: 10 } },
  }), { A_JENT_MCP_TOKEN: token });
  const body = await response.json();
  assert.equal(body.result.isError, true);
  assert.equal(called, false);
});

test("Lever tool returns normalized public job records", async t => {
  const originalFetch = globalThis.fetch;
  t.after(() => { globalThis.fetch = originalFetch; });
  globalThis.fetch = async url => {
    assert.match(String(url), /^https:\/\/api\.lever\.co\/v0\/postings\/example-company\?mode=json$/);
    return new Response(JSON.stringify([{
      id: "lever-1", text: "Backend Engineer", hostedUrl: "https://jobs.lever.co/example-company/lever-1",
      categories: { location: "India" }, descriptionPlain: "Python backend services", createdAt: 1796120000000,
    }]), { status: 200, headers: { "content-type": "application/json" } });
  };
  const response = await worker.fetch(rpcRequest({
    jsonrpc: "2.0", id: 6, method: "tools/call",
    params: { name: "search_lever_jobs", arguments: { company_slug: "example-company", query: "backend engineer", location: "India", limit: 10 } },
  }), { A_JENT_MCP_TOKEN: token });
  const body = await response.json();
  assert.equal(body.result.isError, false);
  const output = JSON.parse(body.result.content[0].text);
  assert.equal(output.jobs[0].source, "Lever");
  assert.equal(output.jobs[0].title, "Backend Engineer");
});

test("Ashby tool returns normalized public job records", async t => {
  const originalFetch = globalThis.fetch;
  t.after(() => { globalThis.fetch = originalFetch; });
  globalThis.fetch = async url => {
    assert.match(String(url), /^https:\/\/api\.ashbyhq\.com\/posting-api\/job-board\/example-company/);
    return new Response(JSON.stringify({ jobs: [{
      id: "ashby-1", title: "Data Engineer", jobUrl: "https://jobs.ashbyhq.com/example-company/ashby-1",
      location: "India", descriptionPlain: "Python and SQL", publishedAt: "2026-12-01T10:00:00Z", isListed: true,
    }] }), { status: 200, headers: { "content-type": "application/json" } });
  };
  const response = await worker.fetch(rpcRequest({
    jsonrpc: "2.0", id: 7, method: "tools/call",
    params: { name: "search_ashby_jobs", arguments: { company_slug: "example-company", query: "data engineer", location: "India", limit: 10 } },
  }), { A_JENT_MCP_TOKEN: token });
  const body = await response.json();
  assert.equal(body.result.isError, false);
  const output = JSON.parse(body.result.content[0].text);
  assert.equal(output.jobs[0].source, "Ashby");
  assert.equal(output.jobs[0].title, "Data Engineer");
});

test("Arbeitnow tool retains the canonical listing URL and source", async t => {
  const originalFetch = globalThis.fetch;
  t.after(() => { globalThis.fetch = originalFetch; });
  globalThis.fetch = async url => {
    assert.equal(String(url), "https://www.arbeitnow.com/api/job-board-api?page=1");
    return new Response(JSON.stringify({ data: [{
      slug: "python-engineer-1", title: "Python Engineer", company_name: "Example",
      url: "https://www.arbeitnow.com/jobs/python-engineer-1", location: "Berlin",
      description: "Python and machine learning", created_at: "2026-12-01T10:00:00Z",
    }] }), { status: 200, headers: { "content-type": "application/json" } });
  };
  const response = await worker.fetch(rpcRequest({
    jsonrpc: "2.0", id: 8, method: "tools/call",
    params: { name: "search_arbeitnow_jobs", arguments: { query: "python engineer", location: "Berlin", limit: 10 } },
  }), { A_JENT_MCP_TOKEN: token });
  const body = await response.json();
  assert.equal(body.result.isError, false);
  const output = JSON.parse(body.result.content[0].text);
  assert.equal(output.jobs[0].source, "Arbeitnow");
  assert.equal(output.jobs[0].url, "https://www.arbeitnow.com/jobs/python-engineer-1");
});

test("Remote OK tool skips API metadata and retains provider attribution", async t => {
  const originalFetch = globalThis.fetch;
  t.after(() => { globalThis.fetch = originalFetch; });
  globalThis.fetch = async url => {
    assert.equal(String(url), "https://remoteok.com/api");
    return new Response(JSON.stringify([
      { legal: "API metadata; not a job listing" },
      {
        id: 42, position: "Software Engineer", company: "Example",
        url: "https://remoteok.com/remote-jobs/42", location: "Remote",
        description: "Build software systems", date: "2026-12-01T10:00:00Z",
      },
    ]), { status: 200, headers: { "content-type": "application/json" } });
  };
  const response = await worker.fetch(rpcRequest({
    jsonrpc: "2.0", id: 9, method: "tools/call",
    params: { name: "search_remoteok_jobs", arguments: { query: "software engineer", location: "Any", limit: 10 } },
  }), { A_JENT_MCP_TOKEN: token });
  const body = await response.json();
  assert.equal(body.result.isError, false);
  const output = JSON.parse(body.result.content[0].text);
  assert.equal(output.count, 1);
  assert.equal(output.jobs[0].source, "RemoteOK");
  assert.equal(output.jobs[0].url, "https://remoteok.com/remote-jobs/42");
});

test("Jobicy tool normalizes public remote listings and filters by query", async t => {
  const originalFetch = globalThis.fetch;
  t.after(() => { globalThis.fetch = originalFetch; });
  globalThis.fetch = async url => {
    assert.equal(String(url), "https://jobicy.com/api/v2/remote-jobs");
    return new Response(JSON.stringify({ jobs: [{
      id: 501, jobTitle: "Python Software Engineer", companyName: "Example",
      url: "https://jobicy.com/jobs/501", jobGeo: "Remote",
      jobExcerpt: "Build Python software", pubDate: "2026-12-01T10:00:00Z",
    }, {
      id: 502, jobTitle: "Product Designer", companyName: "Other",
      url: "https://jobicy.com/jobs/502", jobGeo: "Remote",
      jobExcerpt: "Design product experiences",
    }] }), { status: 200, headers: { "content-type": "application/json" } });
  };
  const response = await worker.fetch(rpcRequest({
    jsonrpc: "2.0", id: 11, method: "tools/call",
    params: { name: "search_jobicy_jobs", arguments: { query: "python engineer", location: "India", limit: 10 } },
  }), { A_JENT_MCP_TOKEN: token });
  const body = await response.json();
  assert.equal(body.result.isError, false);
  const output = JSON.parse(body.result.content[0].text);
  assert.equal(output.count, 1);
  assert.equal(output.jobs[0].source, "Jobicy");
  assert.equal(output.jobs[0].url, "https://jobicy.com/jobs/501");
});

test("Hacker News tool searches the latest Who's Hiring thread and links to comments", async t => {
  const originalFetch = globalThis.fetch;
  t.after(() => { globalThis.fetch = originalFetch; });
  globalThis.fetch = async url => {
    const parsed = new URL(String(url));
    if (parsed.hostname === "hn.algolia.com" && parsed.pathname.endsWith("/search_by_date")) {
      assert.equal(parsed.searchParams.get("tags"), "story,author_whoishiring");
      return new Response(JSON.stringify({ hits: [{ objectID: "12345" }] }), {
        status: 200, headers: { "content-type": "application/json" },
      });
    }
    assert.equal(String(url), "https://hn.algolia.com/api/v1/items/12345");
    return new Response(JSON.stringify({ children: [{
      id: 67890, text: "ExampleCo | Senior Software Engineer | India | Python and distributed systems",
      created_at: "2026-12-01T10:00:00Z",
    }] }), { status: 200, headers: { "content-type": "application/json" } });
  };
  const response = await worker.fetch(rpcRequest({
    jsonrpc: "2.0", id: 12, method: "tools/call",
    params: { name: "search_hacker_news_jobs", arguments: { query: "software engineer", location: "India", limit: 10 } },
  }), { A_JENT_MCP_TOKEN: token });
  const body = await response.json();
  assert.equal(body.result.isError, false);
  const output = JSON.parse(body.result.content[0].text);
  assert.equal(output.count, 1);
  assert.equal(output.jobs[0].source, "Hacker News Who's Hiring");
  assert.equal(output.jobs[0].company, "ExampleCo");
  assert.equal(output.jobs[0].url, "https://news.ycombinator.com/item?id=67890");
});

test("Artificial Intelligence Jobs tool sends bounded search terms and preserves listing links", async t => {
  const originalFetch = globalThis.fetch;
  t.after(() => { globalThis.fetch = originalFetch; });
  globalThis.fetch = async url => {
    const parsed = new URL(String(url));
    assert.equal(parsed.origin, "https://artificialintelligencejobs.co");
    assert.equal(parsed.pathname, "/api/jobs");
    assert.equal(parsed.searchParams.get("q"), "machine learning");
    assert.equal(parsed.searchParams.get("city"), "London");
    assert.equal(parsed.searchParams.get("limit"), "100");
    return new Response(JSON.stringify({ jobs: [{
      id: "ml-1", title: "Machine Learning Engineer", company: "Example",
      url: "https://artificialintelligencejobs.co/jobs/ml-1", location: "London",
      description: "Machine learning models",
    }] }), { status: 200, headers: { "content-type": "application/json" } });
  };
  const response = await worker.fetch(rpcRequest({
    jsonrpc: "2.0", id: 10, method: "tools/call",
    params: {
      name: "search_artificial_intelligence_jobs",
      arguments: { query: "machine learning", location: "London", limit: 10 },
    },
  }), { A_JENT_MCP_TOKEN: token });
  const body = await response.json();
  assert.equal(body.result.isError, false);
  const output = JSON.parse(body.result.content[0].text);
  assert.equal(output.jobs[0].source, "Artificial Intelligence Jobs");
  assert.equal(output.jobs[0].url, "https://artificialintelligencejobs.co/jobs/ml-1");
});
