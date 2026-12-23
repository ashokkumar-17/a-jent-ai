"""
Coaching Feature Complete Removal Tests
---------------------------------------
Verifies:
1. Coaching is absent from desktop and mobile navigation in dashboard/index.html.
2. Coaching view (<section id="view-coaching">) is removed.
3. Separate Interview feature is preserved in navigation and views.
4. All other navigation routes (jobs, resume, profile, agent, interview, log, notifications, help, settings) continue working.
5. No dead coaching route or event handler remains in dashboard.js.
6. /api/coaching endpoint is completely removed and returns HTTP 404 for both unauthenticated and authenticated requests.
"""

import json
import re
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DASHBOARD_DIR = PROJECT_ROOT / "dashboard"

import sys
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import db
from dashboard.app import app


class TestCoachingRemoval(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app.config["TESTING"] = True
        app.config["WTF_CSRF_ENABLED"] = False

    def setUp(self):
        self.client = app.test_client()

    def test_coaching_absent_from_index_html_navigation(self):
        """Coaching navigation button is absent from sidebar and markup."""
        index_html = (DASHBOARD_DIR / "index.html").read_text(encoding="utf-8")
        self.assertNotIn('data-route="coaching"', index_html)
        self.assertNotIn('id="view-coaching"', index_html)
        self.assertNotIn('id="refreshCoachingBtn"', index_html)
        self.assertNotIn('id="coachingContent"', index_html)

    def test_interview_feature_is_preserved_in_navigation(self):
        """The separate Interview feature remains in sidebar navigation and view list."""
        index_html = (DASHBOARD_DIR / "index.html").read_text(encoding="utf-8")
        self.assertIn('data-route="interview"', index_html)
        self.assertIn('id="view-interview"', index_html)

    def test_other_navigation_routes_preserved(self):
        """All non-coaching routes exist in primary navigation."""
        index_html = (DASHBOARD_DIR / "index.html").read_text(encoding="utf-8")
        required_routes = ["jobs", "resume", "profile", "agent", "interview", "log", "notifications", "help", "settings"]
        for route in required_routes:
            self.assertIn(f'data-route="{route}"', index_html, f"Route '{route}' missing from navigation.")

    def test_no_dead_coaching_route_in_dashboard_js(self):
        """ROUTES and route dispatch in dashboard.js do not reference coaching."""
        js_content = (DASHBOARD_DIR / "dashboard.js").read_text(encoding="utf-8")
        # Ensure coaching route is not defined in ROUTES object
        self.assertNotIn("coaching: {", js_content)
        # Ensure renderCoaching function does not exist
        self.assertNotIn("function renderCoaching", js_content)
        self.assertNotIn("renderCoaching()", js_content)
        # Ensure refresh-coaching action is not handled
        self.assertNotIn("refresh-coaching", js_content)

    def test_interview_and_other_routes_remain_in_dashboard_js(self):
        """Interview and standard routes remain defined in dashboard.js ROUTES."""
        js_content = (DASHBOARD_DIR / "dashboard.js").read_text(encoding="utf-8")
        self.assertIn("interview: {", js_content)
        self.assertIn("jobs: {", js_content)
        self.assertIn("resume: {", js_content)
        self.assertIn("profile: {", js_content)
        self.assertIn("agent: {", js_content)

    def test_api_coaching_endpoint_returns_404(self):
        """The /api/coaching endpoint has been deleted and returns 404."""
        # Unauthenticated request
        res_unauth = self.client.get("/api/coaching")
        self.assertEqual(res_unauth.status_code, 404)

        # Authenticated request
        token_res = self.client.get("/api/csrf-token")
        csrf_token = json.loads(token_res.data.decode("utf-8")).get("csrf_token", "")
        self.client.post(
            "/api/auth/register",
            data=json.dumps({"email": "test_coaching_removed@example.com", "password": "Password123!", "name": "Tester"}),
            headers={"Content-Type": "application/json", "X-CSRFToken": csrf_token},
        )
        res_auth = self.client.get("/api/coaching")
        self.assertEqual(res_auth.status_code, 404)


if __name__ == "__main__":
    unittest.main()
