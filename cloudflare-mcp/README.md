# A-JENT Cloudflare MCP Worker

This Worker exposes a private, read-only MCP Streamable HTTP endpoint for public job postings from:

- Greenhouse public Job Board API
- Lever public Postings API (global, with EU fallback)
- Ashby public Job Postings API
- Arbeitnow public Job Board API
- Remote OK public jobs API
- Jobicy public remote jobs API
- Hacker News Who's Hiring threads via the Algolia API
- Artificial Intelligence Jobs public jobs API

It does not scrape pages, submit applications, or send resume/profile data to job providers. Company board slugs are supplied by A-JENT configuration. Each listing retains its provider name and canonical job URL.

## Why these sources

The upstream endpoints are documented as public job-posting retrieval endpoints:

- Greenhouse: https://docs.greenhouse.io/job-board
- Lever: https://github.com/lever/postings-api
- Ashby: https://developers.ashbyhq.com/docs/public-job-posting-api
- Arbeitnow: https://www.arbeitnow.com/api
- Remote OK: https://remoteok.com/api
- Jobicy: https://jobicy.com/api/v2/remote-jobs
- Hacker News Algolia API: https://hn.algolia.com/api
- Artificial Intelligence Jobs: https://artificialintelligencejobs.co/api/jobs

The Worker only makes bounded GET requests to fixed provider hostnames. It validates board slugs and never accepts arbitrary URLs. Public endpoints can still rate-limit or change; successful live provider smoke tests are a deployment gate. Remote OK listings retain their source attribution and Remote OK links.

## Direct MCP providers

A-JENT can additionally connect directly to the verified read-only MCP search tools for AI Dev Jobs, AI Trainer Work, Level, and Present of AI. Enable each one separately in A-JENT's ignored local `.env` using `JOBS_MCP_<PROVIDER>_ENABLED=true`. Their URLs and source-specific query defaults are in the repository's `.env.example`.

A-JENT pins each direct server to a specific listing-search tool: `search_jobs` for AI Dev Jobs, AI Trainer Work, and Level; `find_ai_jobs` for Present of AI. The AI Dev Jobs server does not mark its tools read-only, so only its reviewed exact `search_jobs` tool is permitted; its resume, approval, and application tools remain blocked. The other selected tools must also advertise `readOnlyHint: true`. Credentials are configured per provider and are never copied from the Cloudflare Worker token. Only search text and location are sent; resumes and profile data are not.

Freehire is not enabled because product display requires a paid API plan. DevITjobs UK has no verified public feed endpoint; TryHired provides career data rather than vacancy listings; Openpath's verified site is for building access, not jobs.

## Deploy

Requires Node.js 20+ and a free Cloudflare account.

```powershell
cd cloudflare-mcp
npm install
npx wrangler login
```

Create a long random token locally and add it as a Cloudflare secret. Do not put it in source control or send it in chat.

```powershell
npx wrangler secret put A_JENT_MCP_TOKEN
npx wrangler deploy
```

The endpoint will be:

```text
https://a-jent-public-jobs-mcp.<your-workers-subdomain>.workers.dev/mcp
```

Health check:

```text
https://a-jent-public-jobs-mcp.<your-workers-subdomain>.workers.dev/health
```

For local development, copy `.dev.vars.example` to `.dev.vars`, replace the example token, then run:

```powershell
npx wrangler dev
npm test
```

## Connect A-JENT

In the A-JENT repository's ignored local `.env` file, configure:

```env
JOBS_MCP_ENABLED=true
JOBS_MCP_URL=https://a-jent-public-jobs-mcp.YOUR-SUBDOMAIN.workers.dev/mcp
JOBS_MCP_API_KEY=THE_SAME_SECRET_AS_A_JENT_MCP_TOKEN
JOBS_MCP_QUERY=software engineer
JOBS_MCP_LOCATION=India
JOBS_MCP_RESULT_LIMIT=50
JOBS_MCP_GREENHOUSE_COMPANY_SLUGS=company-one,company-two
JOBS_MCP_LEVER_COMPANY_SLUGS=company-three
JOBS_MCP_ASHBY_COMPANY_SLUGS=company-four
# Optional direct sources (set true only for the providers you want to query):
JOBS_MCP_AI_DEV_JOBS_ENABLED=false
JOBS_MCP_AI_TRAINER_WORK_ENABLED=false
JOBS_MCP_LEVEL_ENABLED=false
JOBS_MCP_PRESENT_OF_AI_ENABLED=false
```

Replace the example company slugs with real career-board slugs. Do not paste the token into chat or commit `.env`.

The existing A-JENT MCP client sends `Authorization: Bearer <JOBS_MCP_API_KEY>` only to this Worker, discovers tools, enforces read-only tool policy, and normalizes returned jobs. The eight Worker tool names and argument schemas are compatible with `a_jent/mcp_job_sources.py`. If `JOBS_MCP_ALLOWED_TOOLS` is set, include `search_jobicy_jobs` and `search_hacker_news_jobs` to allow these new feeds. Direct-provider credentials, if required, use their own provider-specific environment variables.

## Verification checklist

1. `npm test` passes locally.
2. `/health` returns `status: ok`.
3. MCP `initialize` and `tools/list` succeed with the bearer token.
4. Each configured company slug and public feed tool returns live postings (or a documented empty result).
5. A-JENT's `GET /api/ai/health` reports the expected MCP provider configuration.
6. A real A-JENT search stores jobs, retains source links, and deduplicates repeated listings.

Do not mark a provider live just because the Worker deployed. A provider is verified only after its live board request succeeds and records are normalized by A-JENT.

## Free-tier caveats

Cloudflare Workers Free has usage and CPU limits. Public ATS endpoints may impose their own throttling and can change without notice. The Worker uses a short edge cache to reduce repeated upstream calls. There is no guarantee of unlimited or permanently free operation.
