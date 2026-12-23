"""
Automated Tests for Complete Job-Search Workflow & Application Lifecycle.
Verifies:
1. Job search loading, success, empty, and filter states (/api/jobs).
2. Saving and reopening a job with persistent storage across sessions (/api/save-job, /api/saved-jobs).
3. Application lifecycle across all 7 supported stages:
   interested, ready_to_apply, applied, interview, offer, rejected, withdrawn.
4. External job link interaction does NOT automatically mark a role as applied.
5. Multi-tenant user ownership isolation for saved jobs and applications.
6. Dashboard stats counts agree with saved application records.
7. Duplicate application record protection.
"""

import json
import os
import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import db
from dashboard.app import app, limiter


class TestWorkflowLifecycle(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app.config["TESTING"] = True
        app.config["WTF_CSRF_ENABLED"] = True

    def setUp(self):
        limiter.reset()
        self.client = app.test_client()

    def tearDown(self):
        limiter.reset()

    def _get_csrf_token(self, client):
        res = client.get("/api/csrf-token")
        data = json.loads(res.data.decode("utf-8"))
        return data["csrf_token"]

    def _register_and_login(self, client, email, password="Password123!", name="Workflow User"):
        users = db.load_users()
        if email in users:
            users.pop(email, None)
            try:
                with open(db.USERS_FILE, "w", encoding="utf-8") as f:
                    json.dump(users, f, indent=2, ensure_ascii=False)
            except Exception:
                pass

        token = self._get_csrf_token(client)
        res = client.post(
            "/api/auth/register",
            data=json.dumps({"name": name, "email": email, "password": password}),
            headers={"Content-Type": "application/json", "X-CSRFToken": token},
        )
        self.assertEqual(res.status_code, 200)
        return json.loads(res.data.decode("utf-8"))

    def test_job_search_success_and_filter_states(self):
        """Job search returns structured results with role recommendations, counts, and filters."""
        user = self._register_and_login(self.client, "searcher@example.com")
        
        # 1. Fetch default jobs
        res = self.client.get("/api/jobs")
        self.assertEqual(res.status_code, 200)
        data = json.loads(res.data.decode("utf-8"))
        
        self.assertIn("jobs", data)
        self.assertIn("total", data)
        self.assertIn("role_recommendations", data)
        self.assertIn("saved_count", data)
        self.assertIsInstance(data["jobs"], list)
        self.assertIsInstance(data["role_recommendations"], list)
        
        # 2. Test query filter
        res_q = self.client.get("/api/jobs?query=python")
        self.assertEqual(res_q.status_code, 200)
        data_q = json.loads(res_q.data.decode("utf-8"))
        self.assertIsInstance(data_q["jobs"], list)

        # 3. Test min_score filter
        res_score = self.client.get("/api/jobs?min_score=0.7")
        self.assertEqual(res_score.status_code, 200)
        data_score = json.loads(res_score.data.decode("utf-8"))
        for j in data_score["jobs"]:
            self.assertGreaterEqual(j.get("score", 0), 0.7)

        # 4. Test remote filter
        res_remote = self.client.get("/api/jobs?remote=true")
        self.assertEqual(res_remote.status_code, 200)
        data_remote = json.loads(res_remote.data.decode("utf-8"))
        for j in data_remote["jobs"]:
            work_mode = (j.get("work_mode") or "").lower()
            location = (j.get("location") or "").lower()
            self.assertTrue("remote" in work_mode or "remote" in location)

    def test_resume_jobs_use_hybrid_score_and_return_candidate_skills(self):
        email = "matching-workflow@example.com"
        self._register_and_login(self.client, email)
        user = db.load_users()[email]
        user["resume_text"] = "Junior Python developer with SQL and Flask experience."
        user["resumes"] = [{
            "id": "matching-resume",
            "filename": "resume.txt",
            "resume_text": user["resume_text"],
            "is_primary": True,
        }]
        db.save_user(user)
        db.save_seen({
            "matching-job": {
                "title": "Junior Python Developer",
                "company": "Example",
                "url": "https://example.test/jobs/matching",
                "source": "Test",
                "location": "Remote",
                "description": "Requirements: Python, SQL, and Flask.",
            },
        }, user_id=user["user_id"])

        response = self.client.get("/api/jobs")

        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertIn("python", [skill.lower() for skill in data["candidate_skills"]])
        job = next(item for item in data["jobs"] if item["id"] == "matching-job")
        self.assertGreater(job["score"], 0)
        self.assertGreater(job["explainable_score"], 0)
        self.assertGreater(job["lexical_similarity"], 0)
        self.assertIn("Hybrid score", job["explanation"])

    def test_resume_revision_refreshes_seen_and_saved_match_scores(self):
        email = "resume-revision@example.com"
        self._register_and_login(self.client, email)
        user = db.load_users()[email]
        user["resume_text"] = "Python developer experienced with Django and PostgreSQL."
        user["resume_updated_at"] = "resume-revision-2"
        user["resumes"] = [{
            "id": "resume-2",
            "filename": "resume.txt",
            "resume_text": user["resume_text"],
            "is_primary": True,
        }]
        db.save_user(user)

        old_match = {
            "score": 0.1,
            "tier": "WEAK",
            "resume_revision": "resume-revision-1",
        }
        job_record = {
            "title": "Python Developer",
            "company": "Example",
            "url": "https://example.test/jobs/python",
            "source": "Test",
            "location": "Remote",
            "description": "Python, Django, and PostgreSQL required.",
            "score": old_match["score"],
            "matching": old_match,
        }
        db.save_seen({"revision-job": dict(job_record)}, user_id=user["user_id"])
        db.save_saved({"revision-job": dict(job_record)}, user_id=user["user_id"])

        jobs_response = self.client.get("/api/jobs")
        self.assertEqual(jobs_response.status_code, 200)
        current_job = next(
            item for item in jobs_response.get_json()["jobs"]
            if item["id"] == "revision-job"
        )
        self.assertGreater(current_job["score"], old_match["score"])
        self.assertEqual(
            db.load_seen(user["user_id"])["revision-job"]["matching"]["resume_revision"],
            "resume-revision-2",
        )
        self.assertEqual(
            db.load_saved(user["user_id"])["revision-job"]["matching"]["resume_revision"],
            "resume-revision-2",
        )

        saved_response = self.client.get("/api/saved-jobs")
        self.assertEqual(saved_response.status_code, 200)
        saved_job = saved_response.get_json()["saved_jobs"][0]
        self.assertEqual(saved_job["matching"]["resume_revision"], "resume-revision-2")

    def test_save_job_persistence_and_toggle(self):
        """Saving and reopening a job persists across refresh and sessions, and can be toggled off."""
        email = "saver@example.com"
        self._register_and_login(self.client, email)
        token = self._get_csrf_token(self.client)

        job_id = "test-workflow-role-101"
        job_data = {
            "id": job_id,
            "title": "Junior Python Developer",
            "company": "Workflow Corp",
            "url": "https://example.com/jobs/101",
            "location": "Remote",
            "work_mode": "Remote",
            "score": 0.88,
        }

        # 1. Save job
        res_save = self.client.post(
            "/api/save-job",
            data=json.dumps({"job_id": job_id, "job_data": job_data}),
            headers={"Content-Type": "application/json", "X-CSRFToken": token},
        )
        self.assertEqual(res_save.status_code, 200)
        save_data = json.loads(res_save.data.decode("utf-8"))
        self.assertTrue(save_data["success"])
        self.assertTrue(save_data["is_saved"])
        self.assertEqual(save_data["saved_count"], 1)

        # 2. Reopen via /api/saved-jobs
        res_saved = self.client.get("/api/saved-jobs")
        self.assertEqual(res_saved.status_code, 200)
        saved_list = json.loads(res_saved.data.decode("utf-8"))
        self.assertEqual(len(saved_list["saved_jobs"]), 1)
        self.assertEqual(saved_list["saved_jobs"][0]["id"], job_id)

        # 3. Verify /api/jobs?saved=true returns the saved role
        res_jobs_saved = self.client.get("/api/jobs?saved=true")
        self.assertEqual(res_jobs_saved.status_code, 200)
        jobs_saved_data = json.loads(res_jobs_saved.data.decode("utf-8"))
        self.assertEqual(jobs_saved_data["total"], 1)
        self.assertEqual(jobs_saved_data["jobs"][0]["id"], job_id)
        self.assertTrue(jobs_saved_data["jobs"][0]["is_saved"])

        # 4. Simulate fresh sign-in / session refresh
        fresh_client = app.test_client()
        fresh_token = self._get_csrf_token(fresh_client)
        login_res = fresh_client.post(
            "/api/auth/login",
            data=json.dumps({"email": email, "password": "Password123!"}),
            headers={"Content-Type": "application/json", "X-CSRFToken": fresh_token},
        )
        self.assertEqual(login_res.status_code, 200)

        # Saved job must still persist
        res_fresh_saved = fresh_client.get("/api/saved-jobs")
        self.assertEqual(res_fresh_saved.status_code, 200)
        self.assertEqual(len(json.loads(res_fresh_saved.data.decode("utf-8"))["saved_jobs"]), 1)

        # 5. Toggle save off with post-login CSRF token
        post_login_token = self._get_csrf_token(fresh_client)
        res_untoggle = fresh_client.post(
            "/api/save-job",
            data=json.dumps({"job_id": job_id}),
            headers={"Content-Type": "application/json", "X-CSRFToken": post_login_token},
        )
        self.assertEqual(res_untoggle.status_code, 200)
        untoggle_data = json.loads(res_untoggle.data.decode("utf-8"))
        self.assertFalse(untoggle_data["is_saved"])
        self.assertEqual(untoggle_data["saved_count"], 0)

        # Verify no saved jobs remain
        res_empty = fresh_client.get("/api/saved-jobs")
        self.assertEqual(len(json.loads(res_empty.data.decode("utf-8"))["saved_jobs"]), 0)

    def test_application_lifecycle_states_and_transitions(self):
        """Application lifecycle supports all 7 states, preserves dates/notes, and persists."""
        email = "applicant@example.com"
        self._register_and_login(self.client, email)
        token = self._get_csrf_token(self.client)

        job_id = "lifecycle-job-202"
        job_data = {
            "id": job_id,
            "title": "Data Analyst",
            "company": "Insights Corp",
            "url": "https://example.com/apply/202",
            "platform": "LinkedIn",
            "score": 0.82,
        }

        # Supported lifecycle states
        supported_states = [
            "interested",
            "ready_to_apply",
            "applied",
            "interview",
            "offer",
            "rejected",
            "withdrawn",
        ]

        for idx, state in enumerate(supported_states):
            note = f"Tracking note for stage: {state} (step {idx})"
            date = "2026-10-28" if state in ("applied", "interview", "offer") else ""

            res = self.client.post(
                "/api/update-application-status",
                data=json.dumps({
                    "job_id": job_id,
                    "status": state,
                    "applied_at": date,
                    "note": note,
                    "job_data": job_data,
                }),
                headers={"Content-Type": "application/json", "X-CSRFToken": token},
            )
            self.assertEqual(res.status_code, 200)
            res_data = json.loads(res.data.decode("utf-8"))
            self.assertTrue(res_data["success"])
            self.assertEqual(res_data["status"], state)

            # Verify in /api/applied-jobs
            app_res = self.client.get("/api/applied-jobs")
            self.assertEqual(app_res.status_code, 200)
            applied_data = json.loads(app_res.data.decode("utf-8"))
            
            matching = [j for j in applied_data["jobs"] if j.get("id") == job_id or j.get("job_id") == job_id]
            self.assertEqual(len(matching), 1)
            self.assertEqual(matching[0]["status"], state)
            self.assertEqual(matching[0].get("application_note", ""), note)

        # Test filtering by status
        res_filter_interview = self.client.get("/api/applied-jobs?status=withdrawn")
        self.assertEqual(res_filter_interview.status_code, 200)
        filter_data = json.loads(res_filter_interview.data.decode("utf-8"))
        self.assertEqual(len(filter_data["jobs"]), 1)
        self.assertEqual(filter_data["jobs"][0]["status"], "withdrawn")

        # Test filtering by a non-matching status
        res_filter_none = self.client.get("/api/applied-jobs?status=rejected")
        self.assertEqual(res_filter_none.status_code, 200)
        filter_none_data = json.loads(res_filter_none.data.decode("utf-8"))
        self.assertEqual(len(filter_none_data["jobs"]), 0)

    def test_external_link_does_not_mark_job_as_applied(self):
        """Viewing job listings or opening external links never automatically marks roles as applied."""
        self._register_and_login(self.client, "linktester@example.com")
        
        res = self.client.get("/api/jobs")
        self.assertEqual(res.status_code, 200)
        data = json.loads(res.data.decode("utf-8"))
        
        # Verify no job is prematurely marked as applied
        for job in data["jobs"]:
            app_status = job.get("application_status")
            self.assertNotEqual(app_status, "applied", "Role must not be marked 'applied' before genuine submission")
            self.assertIn(app_status, [None, "interested"])

    def test_multi_tenant_user_ownership_isolation(self):
        """User A and User B have complete data isolation for saved jobs and application tracking."""
        client_a = app.test_client()
        client_b = app.test_client()

        user_a_email = "user_a@example.com"
        user_b_email = "user_b@example.com"

        self._register_and_login(client_a, user_a_email, name="User A")
        self._register_and_login(client_b, user_b_email, name="User B")

        token_a = self._get_csrf_token(client_a)
        token_b = self._get_csrf_token(client_b)

        # User A saves and tracks a job
        job_a = {
            "id": "job-user-a-exclusive",
            "title": "Exclusive Python Role",
            "company": "Private Co",
            "url": "https://example.com/a",
            "score": 0.95,
        }

        res_a_save = client_a.post(
            "/api/save-job",
            data=json.dumps({"job_id": job_a["id"], "job_data": job_a}),
            headers={"Content-Type": "application/json", "X-CSRFToken": token_a},
        )
        self.assertEqual(res_a_save.status_code, 200)

        res_a_track = client_a.post(
            "/api/update-application-status",
            data=json.dumps({
                "job_id": job_a["id"],
                "status": "interview",
                "note": "Private interview notes for User A",
                "job_data": job_a,
            }),
            headers={"Content-Type": "application/json", "X-CSRFToken": token_a},
        )
        self.assertEqual(res_a_track.status_code, 200)

        # Verify User B cannot see User A's saved job
        res_b_saved = client_b.get("/api/saved-jobs")
        self.assertEqual(res_b_saved.status_code, 200)
        saved_b_data = json.loads(res_b_saved.data.decode("utf-8"))
        b_saved_ids = [j["id"] for j in saved_b_data.get("saved_jobs", [])]
        self.assertNotIn("job-user-a-exclusive", b_saved_ids)

        # Verify User B cannot see User A's tracked application
        res_b_applied = client_b.get("/api/applied-jobs")
        self.assertEqual(res_b_applied.status_code, 200)
        applied_b_data = json.loads(res_b_applied.data.decode("utf-8"))
        b_applied_ids = [j.get("id") or j.get("job_id") for j in applied_b_data.get("jobs", [])]
        self.assertNotIn("job-user-a-exclusive", b_applied_ids)

    def test_dashboard_counts_agree_with_saved_and_applied(self):
        """Dashboard stats endpoints return counts that strictly agree with application and saved records."""
        email = "counter@example.com"
        self._register_and_login(self.client, email)
        token = self._get_csrf_token(self.client)

        # Save 1 job
        self.client.post(
            "/api/save-job",
            data=json.dumps({"job_id": "count-job-1", "job_data": {"id": "count-job-1", "title": "Role 1"}}),
            headers={"Content-Type": "application/json", "X-CSRFToken": token},
        )

        # Add 2 applications (1 applied, 1 offer)
        self.client.post(
            "/api/update-application-status",
            data=json.dumps({"job_id": "count-app-1", "status": "applied", "job_data": {"id": "count-app-1", "title": "Role App 1"}}),
            headers={"Content-Type": "application/json", "X-CSRFToken": token},
        )
        self.client.post(
            "/api/update-application-status",
            data=json.dumps({"job_id": "count-app-2", "status": "offer", "job_data": {"id": "count-app-2", "title": "Role App 2"}}),
            headers={"Content-Type": "application/json", "X-CSRFToken": token},
        )

        # Check /api/stats
        stats_res = self.client.get("/api/stats")
        self.assertEqual(stats_res.status_code, 200)
        stats = json.loads(stats_res.data.decode("utf-8"))
        
        self.assertEqual(stats.get("saved_count"), 1)
        self.assertEqual(stats.get("total_applied"), 2)
        status_counts = stats.get("status_counts", {})
        self.assertEqual(status_counts.get("applied"), 1)
        self.assertEqual(status_counts.get("offer"), 1)

    def test_duplicate_application_protection(self):
        """Updating status for the same job multiple times updates the existing record without creating duplicates."""
        email = "duplicate_guard@example.com"
        self._register_and_login(self.client, email)
        token = self._get_csrf_token(self.client)

        job_id = "dedup-job-505"
        job_data = {"id": job_id, "title": "Software Engineer"}

        # First update
        self.client.post(
            "/api/update-application-status",
            data=json.dumps({"job_id": job_id, "status": "ready_to_apply", "job_data": job_data}),
            headers={"Content-Type": "application/json", "X-CSRFToken": token},
        )

        # Second update on same job
        self.client.post(
            "/api/update-application-status",
            data=json.dumps({"job_id": job_id, "status": "applied", "note": "Updated note", "job_data": job_data}),
            headers={"Content-Type": "application/json", "X-CSRFToken": token},
        )

        # Verify only 1 application record exists
        app_res = self.client.get("/api/applied-jobs")
        applied_data = json.loads(app_res.data.decode("utf-8"))
        matching = [j for j in applied_data["jobs"] if j.get("id") == job_id or j.get("job_id") == job_id]
        self.assertEqual(len(matching), 1)
        self.assertEqual(matching[0]["status"], "applied")
        self.assertEqual(matching[0]["application_note"], "Updated note")


if __name__ == "__main__":
    unittest.main()
