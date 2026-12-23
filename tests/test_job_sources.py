"""
Automated Tests for Task 6: Extracted Job Source Discovery (job_sources.py)
---------------------------------------------------------------------------
Verifies:
1. fetch_all_sources() returns the expected contract: tuple(jobs: list, source_counts: dict).
2. Source fetchers normalize responses into the expected job dictionary fields:
   - id, title, company, url, location, description, source, posted_at.
3. Source configuration controls optional sources (Greenhouse, Lever).
4. Browser scrapers remain disabled when BROWSER_ENABLED=false.
5. job_search_agent backward-compatibility imports and delegation work properly.
"""

import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

# Ensure project root is in sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from a_jent import job_sources
import job_search_agent


class TestJobSources(unittest.TestCase):
    def test_fetch_all_sources_return_contract_and_shape(self):
        """The application acquisition pipeline returns MCP jobs only."""
        sample_job = {
            "id": "mcp_remotive_1",
            "title": "Software Engineer Intern",
            "company": "TestCorp",
            "url": "https://example.com/job/1",
            "location": "Remote",
            "description": "Building cool things",
            "source": "Remotive (MCP)",
            "posted_at": "2026-10-01",
        }
        with patch("a_jent.job_sources.mcp_status", return_value={"enabled": True, "configured": True}), \
             patch("a_jent.job_sources.fetch_mcp_jobs", return_value=([sample_job], {"Remotive": 1})) as fetch_mcp, \
             patch("a_jent.job_sources.fetch_remoteok") as remoteok, \
             patch("a_jent.job_sources.fetch_arbeitnow") as arbeitnow, \
             patch("a_jent.job_sources.fetch_jobicy") as jobicy, \
             patch("a_jent.job_sources.fetch_browser_sources") as browser:
            jobs, counts = job_sources.fetch_all_sources(browser_enabled=True)
        self.assertEqual(jobs, [sample_job])
        self.assertEqual(counts, {"Remotive": 1})
        fetch_mcp.assert_called_once()
        remoteok.assert_not_called()
        arbeitnow.assert_not_called()
        jobicy.assert_not_called()
        browser.assert_not_called()

    def test_source_fetchers_produce_expected_job_fields(self):
        """Individual source fetchers parse and produce the standard job dictionary format."""
        expected_fields = {"id", "title", "company", "url", "location", "description", "source", "posted_at"}

        # 1. RemoteOK
        mock_resp_remoteok = MagicMock()
        mock_resp_remoteok.json.return_value = [{
            "id": 12345,
            "position": "Backend Developer Intern",
            "company": "Acme Inc",
            "url": "https://remoteok.com/job/12345",
            "description": "Python, Django backend work.",
            "date": "2026-10-01T12:00:00Z",
        }]
        with patch.object(job_sources, "_safe_get", return_value=mock_resp_remoteok):
            rok_jobs = job_sources.fetch_remoteok()
            self.assertEqual(len(rok_jobs), 1)
            self.assertTrue(expected_fields.issubset(rok_jobs[0].keys()))
            self.assertEqual(rok_jobs[0]["id"], "remoteok_12345")
            self.assertEqual(rok_jobs[0]["source"], "RemoteOK")

        # 2. Arbeitnow
        mock_resp_arbeitnow = MagicMock()
        mock_resp_arbeitnow.json.return_value = {
            "data": [{
                "slug": "arbeit-slug-99",
                "title": "Full Stack Intern",
                "company_name": "Berlin Tech",
                "url": "https://arbeitnow.com/jobs/99",
                "location": "Berlin, Germany",
                "description": "TypeScript & Node.js",
                "created_at": 1700000000,
            }]
        }
        with patch.object(job_sources, "_safe_get", return_value=mock_resp_arbeitnow):
            an_jobs = job_sources.fetch_arbeitnow()
            self.assertEqual(len(an_jobs), 1)
            self.assertTrue(expected_fields.issubset(an_jobs[0].keys()))
            self.assertEqual(an_jobs[0]["id"], "arbeitnow_arbeit-slug-99")
            self.assertEqual(an_jobs[0]["source"], "Arbeitnow")

        # 3. Jobicy
        mock_resp_jobicy = MagicMock()
        mock_resp_jobicy.json.return_value = {
            "jobs": [{
                "id": 456,
                "jobTitle": "Data Analyst Intern",
                "companyName": "Data Co",
                "url": "https://jobicy.com/jobs/456",
                "jobGeo": "Remote",
                "jobExcerpt": "SQL, Tableau",
                "pubDate": "2026-10-01",
            }]
        }
        with patch.object(job_sources, "_safe_get", return_value=mock_resp_jobicy):
            jobicy_jobs = job_sources.fetch_jobicy()
            self.assertEqual(len(jobicy_jobs), 1)
            self.assertTrue(expected_fields.issubset(jobicy_jobs[0].keys()))
            self.assertEqual(jobicy_jobs[0]["id"], "jobicy_456")
            self.assertEqual(jobicy_jobs[0]["source"], "Jobicy")

        # 4. Himalayas
        mock_resp_himalayas = MagicMock()
        mock_resp_himalayas.json.return_value = [{
            "guid": "him-789",
            "title": "Machine Learning Intern",
            "companyName": "AI Labs",
            "applicationLink": "https://himalayas.app/jobs/789",
            "location": "Worldwide",
            "description": "PyTorch, scikit-learn",
            "pubDate": "2026-10-02",
        }]
        with patch.object(job_sources, "_safe_get", return_value=mock_resp_himalayas):
            him_jobs = job_sources.fetch_himalayas()
            self.assertEqual(len(him_jobs), 1)
            self.assertTrue(expected_fields.issubset(him_jobs[0].keys()))
            self.assertEqual(him_jobs[0]["id"], "himalayas_him-789")
            self.assertEqual(him_jobs[0]["source"], "Himalayas")

        # 5. Greenhouse
        mock_resp_gh = MagicMock()
        mock_resp_gh.json.return_value = {
            "jobs": [{
                "id": 1001,
                "title": "SWE Intern - Summer 2026",
                "absolute_url": "https://boards.greenhouse.io/stripe/jobs/1001",
                "location": {"name": "Remote, US"},
                "content": "<p>Write payment infrastructure.</p>",
                "updated_at": "2026-10-01T00:00:00Z",
            }]
        }
        with patch.object(job_sources, "_safe_get", return_value=mock_resp_gh):
            gh_jobs = job_sources.fetch_greenhouse(["stripe"])
            self.assertEqual(len(gh_jobs), 1)
            self.assertTrue(expected_fields.issubset(gh_jobs[0].keys()))
            self.assertEqual(gh_jobs[0]["id"], "greenhouse_1001")
            self.assertEqual(gh_jobs[0]["source"], "Greenhouse (stripe)")

        # 6. Lever
        mock_resp_lever = MagicMock()
        mock_resp_lever.json.return_value = [{
            "id": "lever-2002",
            "text": "Frontend Intern",
            "hostedUrl": "https://jobs.lever.co/netflix/lever-2002",
            "categories": {"location": "Los Gatos, CA"},
            "descriptionPlain": "Build streaming UI.",
        }]
        with patch.object(job_sources, "_safe_get", return_value=mock_resp_lever):
            lever_jobs = job_sources.fetch_lever(["netflix"])
            self.assertEqual(len(lever_jobs), 1)
            self.assertTrue(expected_fields.issubset(lever_jobs[0].keys()))
            self.assertEqual(lever_jobs[0]["id"], "lever_lever-2002")
            self.assertEqual(lever_jobs[0]["source"], "Lever (netflix)")

    def test_mcp_disabled_never_falls_back_to_public_http_sources(self):
        """No direct API/RSS/browser fallback is allowed when MCP is disabled."""
        with patch("a_jent.job_sources.mcp_status", return_value={"enabled": False}), \
             patch("a_jent.job_sources.fetch_mcp_jobs") as fetch_mcp, \
             patch("a_jent.job_sources.fetch_remoteok") as remoteok, \
             patch("a_jent.job_sources.fetch_arbeitnow") as arbeitnow, \
             patch("a_jent.job_sources.fetch_jobicy") as jobicy, \
             patch("a_jent.job_sources.fetch_himalayas") as himalayas, \
             patch("a_jent.job_sources.fetch_remotive") as remotive, \
             patch("a_jent.job_sources.fetch_hn_whoishiring") as hn, \
             patch("a_jent.job_sources.fetch_wwr_rss") as rss, \
             patch("a_jent.job_sources.fetch_linkedin_rss") as linkedin, \
             patch("a_jent.job_sources.fetch_greenhouse") as greenhouse, \
             patch("a_jent.job_sources.fetch_lever") as lever, \
             patch("a_jent.job_sources.fetch_browser_sources") as browser:
            jobs, counts = job_sources.fetch_all_sources(
                greenhouse_slugs=["company_a"],
                lever_slugs=["company_b"],
                browser_enabled=True,
            )
        self.assertEqual(jobs, [])
        self.assertEqual(counts, {})
        fetch_mcp.assert_not_called()
        for adapter in (
            remoteok, arbeitnow, jobicy, himalayas, remotive, hn, rss,
            linkedin, greenhouse, lever, browser,
        ):
            adapter.assert_not_called()

    def test_browser_sources_remain_disabled_when_browser_enabled_false(self):
        """When BROWSER_ENABLED=false, fetch_browser_sources() exits early without invoking Playwright."""
        jobs, counts = job_sources.fetch_browser_sources(enabled=False)
        self.assertEqual(jobs, [])
        self.assertEqual(counts, {})

    def test_job_search_agent_backward_compatibility(self):
        """job_search_agent delegates fetch_all_sources and preserves all public exports."""
        # 1. Functions and session exported from job_search_agent
        self.assertIs(job_search_agent._SESSION, job_sources._SESSION)
        self.assertIs(job_search_agent.fetch_remoteok, job_sources.fetch_remoteok)
        self.assertIs(job_search_agent.fetch_arbeitnow, job_sources.fetch_arbeitnow)
        self.assertIs(job_search_agent.fetch_jobicy, job_sources.fetch_jobicy)
        self.assertIs(job_search_agent.fetch_himalayas, job_sources.fetch_himalayas)
        self.assertIs(job_search_agent.fetch_remotive, job_sources.fetch_remotive)
        self.assertIs(job_search_agent.fetch_hn_whoishiring, job_sources.fetch_hn_whoishiring)
        self.assertIs(job_search_agent.fetch_wwr_rss, job_sources.fetch_wwr_rss)
        self.assertIs(job_search_agent.fetch_linkedin_rss, job_sources.fetch_linkedin_rss)
        self.assertIs(job_search_agent.fetch_greenhouse, job_sources.fetch_greenhouse)
        self.assertIs(job_search_agent.fetch_lever, job_sources.fetch_lever)
        self.assertIs(job_search_agent.fetch_browser_sources, job_sources.fetch_browser_sources)

        # 2. Delegation of fetch_all_sources from job_search_agent
        with patch("a_jent.job_sources.fetch_all_sources", return_value=(["mock_job"], {"Mock": 1})) as mock_fas:
            res = job_search_agent.fetch_all_sources(browser_enabled=False)
            mock_fas.assert_called_once()
            self.assertEqual(res, (["mock_job"], {"Mock": 1}))

    def test_source_fetchers_handle_malformed_json_gracefully(self):
        """When APIs return malformed JSON or HTTP decode errors, adapters log warnings and return empty lists."""
        mock_resp = MagicMock()
        mock_resp.json.side_effect = ValueError("Invalid JSON syntax")

        with patch.object(job_sources, "_safe_get", return_value=mock_resp):
            self.assertEqual(job_sources.fetch_remoteok(), [])
            self.assertEqual(job_sources.fetch_arbeitnow(), [])
            self.assertEqual(job_sources.fetch_jobicy(), [])
            self.assertEqual(job_sources.fetch_himalayas(), [])
            self.assertEqual(job_sources.fetch_remotive(), [])
            self.assertEqual(job_sources.fetch_hn_whoishiring(), [])
            self.assertEqual(job_sources.fetch_greenhouse(["acme"]), [])
            self.assertEqual(job_sources.fetch_lever(["acme"]), [])

    def test_source_fetchers_handle_unexpected_types_and_rate_limits(self):
        """When APIs return rate limit messages, error dictionaries, or wrong types, adapters safely return empty lists."""
        # 1. RemoteOK rate limit dict instead of expected list
        mock_resp_rate_limit = MagicMock()
        mock_resp_rate_limit.json.return_value = {"error": "Rate limit exceeded. Try again later."}
        with patch.object(job_sources, "_safe_get", return_value=mock_resp_rate_limit):
            self.assertEqual(job_sources.fetch_remoteok(), [])

        # 2. Lever returns error dict instead of expected list
        with patch.object(job_sources, "_safe_get", return_value=mock_resp_rate_limit):
            self.assertEqual(job_sources.fetch_lever(["netflix"]), [])

        # 3. Arbeitnow returns list instead of expected dict with "data"
        mock_resp_wrong_type = MagicMock()
        mock_resp_wrong_type.json.return_value = ["not", "a", "dict"]
        with patch.object(job_sources, "_safe_get", return_value=mock_resp_wrong_type):
            self.assertEqual(job_sources.fetch_arbeitnow(), [])
            self.assertEqual(job_sources.fetch_jobicy(), [])
            self.assertEqual(job_sources.fetch_remotive(), [])
            self.assertEqual(job_sources.fetch_greenhouse(["stripe"]), [])

        # 4. Himalayas returns scalar or string
        mock_resp_scalar = MagicMock()
        mock_resp_scalar.json.return_value = "Maintenance mode"
        with patch.object(job_sources, "_safe_get", return_value=mock_resp_scalar):
            self.assertEqual(job_sources.fetch_himalayas(), [])


if __name__ == "__main__":
    unittest.main()

