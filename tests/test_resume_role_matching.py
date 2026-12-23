"""
Tests for Resume-Derived Role Recommendations and Job-to-Resume Matching.
Verifies:
1. Data analytics resume produces Data Analyst / Business Analyst role recommendations.
2. Backend development resume produces Python Developer / Backend recommendations.
3. Changing primary resume changes recommendations based on differing evidence.
4. Missing, 0-byte, or malformed resume files produce clear error states without crashing.
5. Unrelated jobs do not receive inflated scores.
6. Missing required skills are reported accurately.
7. Missing job requirements are not treated as verified matches.
8. Matching results explain the evidence behind their scores with component breakdowns.
9. User-entered target roles do not override contradictory resume evidence.
10. Fallback keywords are never fabricated or presented as extracted facts.
"""

import os
import sys
import tempfile
import unittest
from pathlib import Path

# Ensure project root is in sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from a_jent.resume_parser import extract_resume_text_with_status, get_resume_text
from a_jent.candidate_profiler import (
    CandidateProfile,
    build_candidate_profile_from_text,
    extract_skills_from_text,
)
from a_jent.job_normalizer import JobProfile, normalize_job
from a_jent.explainable_matcher import (
    match_candidate_to_job,
    MatchTier,
)
from a_jent.role_recommender import (
    recommend_roles_for_candidate,
    infer_role_family_for_job,
)


class TestResumeRoleMatching(unittest.TestCase):
    """Test suite for resume evidence extraction, role recommendations, and matching."""

    def setUp(self):
        self.data_analyst_resume_text = """
        JANE DOE
        Email: jane.doe@example.com | Phone: 555-0199 | Location: Chicago, IL
        
        EDUCATION
        Bachelor of Science in Statistics, 2023
        University of Illinois
        Relevant Coursework: Database Systems, Applied Statistics, Data Warehousing, Linear Algebra
        
        TECHNICAL SKILLS
        Programming & Tools: SQL, Python, Tableau, Power BI, Excel, Pandas, NumPy, Data Cleaning, Data Visualization
        Databases: PostgreSQL, MySQL
        
        EXPERIENCE
        Junior Data Analyst Intern | Analytics Corp | Jun 2023 - Present
        - Built automated Tableau dashboards tracking marketing KPIs across 5 product lines.
        - Wrote optimized SQL queries on PostgreSQL to transform raw customer interaction logs.
        - Cleaned and prepared survey datasets using Python and Pandas.
        
        PROJECTS
        Customer Churn Prediction Dashboard:
        - Analyzed customer retention metrics using SQL and Python.
        - Designed interactive Power BI reporting dashboard for business stakeholders.
        
        CERTIFICATIONS
        Google Data Analytics Professional Certificate
        """

        self.python_backend_resume_text = """
        JOHN DEV
        Email: john.dev@example.com | Location: Austin, TX
        
        EDUCATION
        B.S. in Computer Science, 2022
        Relevant Coursework: Operating Systems, Distributed Systems, Data Structures, Algorithms
        
        SKILLS
        Languages: Python, SQL
        Frameworks & Tools: FastAPI, Django, Flask, PostgreSQL, Docker, Redis, REST APIs, Git, Linux
        
        EXPERIENCE
        Backend Software Engineer | CloudSoft | Jan 2023 - Present
        - Developed RESTful microservices using FastAPI and PostgreSQL handling 10k req/min.
        - Containerized backend services with Docker and implemented Redis caching layer.
        - Maintained automated CI/CD pipelines with Git and Linux environments.
        
        PROJECTS
        E-Commerce Microservices Engine:
        - Built asynchronous order processing service using Python and Django.
        """

        self.qa_resume_text = """
        ALICE TESTER
        Email: alice.tester@example.com
        
        EDUCATION
        B.Tech in Information Technology
        
        SKILLS
        Automation & Testing: Selenium, Cypress, Playwright, PyTest, Test Automation, Manual Testing, JIRA, TestRail, Postman
        Languages: Python, JavaScript
        
        EXPERIENCE
        QA Engineer Intern | QualityFirst | 2023 - 2024
        - Automated regression test suite using Selenium WebDriver and PyTest.
        - Created test plans and tracked defect life cycles in JIRA and TestRail.
        """

    def test_data_analytics_resume_produces_relevant_roles(self):
        """A resume containing Data Analytics skills produces relevant role recommendations."""
        profile = build_candidate_profile_from_text(self.data_analyst_resume_text, filename="jane_resume.pdf")
        
        # Verify skills extracted
        skills = profile.extracted_skills
        self.assertIn("sql", skills)
        self.assertIn("tableau", skills)
        self.assertIn("pandas", skills)
        self.assertIn("power bi", skills)
        
        # Verify education and coursework
        self.assertTrue(len(profile.degrees) > 0)
        self.assertTrue(len(profile.coursework) > 0)
        
        # Generate recommendations
        recommendations = recommend_roles_for_candidate(profile)
        self.assertTrue(len(recommendations) > 0)
        
        recommended_titles = [r["role_title"] for r in recommendations]
        # Should recommend Data Analyst or Business Analyst
        has_analyst = any("Data Analyst" in t or "Business Analyst" in t for t in recommended_titles)
        self.assertTrue(has_analyst, f"Expected Data/Business Analyst in recommendations: {recommended_titles}")
        
        top_rec = recommendations[0]
        self.assertIn(top_rec["confidence"], ["HIGH", "MEDIUM"])
        self.assertGreaterEqual(top_rec["fit_score"], 50.0)
        self.assertTrue(len(top_rec["supporting_skills"]) > 0)
        self.assertTrue(len(top_rec["why_it_fits"]) > 0)

    def test_backend_development_resume_produces_backend_roles(self):
        """A resume containing backend-development skills produces relevant backend roles."""
        profile = build_candidate_profile_from_text(self.python_backend_resume_text, filename="john_resume.pdf")
        
        skills = profile.extracted_skills
        self.assertIn("python", skills)
        self.assertIn("fastapi", skills)
        self.assertIn("docker", skills)
        self.assertIn("postgresql", skills)
        
        recommendations = recommend_roles_for_candidate(profile)
        self.assertTrue(len(recommendations) > 0)
        
        recommended_titles = [r["role_title"] for r in recommendations]
        has_backend_or_python = any("Python" in t or "Backend" in t for t in recommended_titles)
        self.assertTrue(has_backend_or_python, f"Expected Python/Backend in recommendations: {recommended_titles}")
        
        top_rec = recommendations[0]
        self.assertEqual(top_rec["confidence"], "HIGH")
        self.assertIn("python", [s.lower() for s in top_rec["supporting_skills"]])

    def test_changing_resume_changes_recommendations(self):
        """Changing the resume changes the recommendations when the evidence differs."""
        data_profile = build_candidate_profile_from_text(self.data_analyst_resume_text, filename="analyst.pdf")
        qa_profile = build_candidate_profile_from_text(self.qa_resume_text, filename="qa.pdf")
        
        data_recs = recommend_roles_for_candidate(data_profile)
        qa_recs = recommend_roles_for_candidate(qa_profile)
        
        data_top_role = data_recs[0]["role_title"]
        qa_top_role = qa_recs[0]["role_title"]
        
        # Recommendations must differ based on evidence
        self.assertNotEqual(data_top_role, qa_top_role)
        self.assertTrue("Analyst" in data_top_role or "Data" in data_top_role)
        self.assertTrue("QA" in qa_top_role or "Test" in qa_top_role or "Quality" in qa_top_role)

    def test_missing_or_malformed_resume_files_produce_clear_error_state(self):
        """Missing or malformed resume files produce a clear error state without crashing."""
        # 1. Non-existent file
        status_missing = extract_resume_text_with_status("non_existent_resume_file_xyz.pdf")
        self.assertFalse(status_missing["success"])
        self.assertEqual(status_missing["status"], "not_found")
        self.assertEqual(status_missing["chars_extracted"], 0)
        self.assertIn("not found", status_missing["error"].lower())

        # 2. 0-byte file
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as f:
            temp_path = f.name
        try:
            status_zero = extract_resume_text_with_status(temp_path)
            self.assertFalse(status_zero["success"])
            self.assertEqual(status_zero["status"], "zero_bytes")
            self.assertEqual(status_zero["chars_extracted"], 0)
        finally:
            if os.path.exists(temp_path):
                os.remove(temp_path)

        # 3. Corrupt file
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as f:
            f.write(b"NOT_A_REAL_PDF_CORRUPT_HEADER_XYZ")
            corrupt_path = f.name
        try:
            status_corrupt = extract_resume_text_with_status(corrupt_path)
            self.assertFalse(status_corrupt["success"])
            self.assertIn(status_corrupt["status"], ["corrupt", "extraction_failed"])
            self.assertEqual(status_corrupt["chars_extracted"], 0)
        finally:
            if os.path.exists(corrupt_path):
                os.remove(corrupt_path)

    def test_unrelated_jobs_do_not_receive_inflated_scores(self):
        """Unrelated jobs do not receive inflated scores."""
        # Candidate has Python backend profile
        candidate = build_candidate_profile_from_text(self.python_backend_resume_text, filename="john.pdf")
        
        # Completely unrelated job: Registered Clinical Nurse
        nurse_job = JobProfile(
            job_id="job-nurse-1",
            title="Registered Nurse (RN) - ICU",
            seniority="Mid-Level",
            work_mode="On-site",
            required_skills=["patient assessment", "bls", "iv therapy", "icu care", "nursing care"],
            preferred_skills=["acls", "epic ehr"],
            raw_location="Chicago, IL",
        )
        
        result = match_candidate_to_job(candidate, nurse_job)
        
        # Score must be low and tier INCOMPATIBLE or WEAK
        self.assertLess(result.overall_score, 0.30)
        self.assertIn(result.tier, [MatchTier.INCOMPATIBLE, MatchTier.WEAK])
        self.assertEqual(len(result.matched_skills), 0)
        self.assertEqual(len(result.missing_required_skills), 5)

    def test_missing_required_skills_reported_correctly(self):
        """Missing required skills are reported correctly."""
        candidate = build_candidate_profile_from_text(self.python_backend_resume_text, filename="john.pdf")
        
        # Job requiring Python, Kubernetes, and Golang
        job = JobProfile(
            job_id="job-backend-k8s",
            title="Cloud Backend Engineer",
            required_skills=["python", "kubernetes", "golang"],
            preferred_skills=[],
        )
        
        result = match_candidate_to_job(candidate, job)
        
        self.assertIn("python", result.matched_skills)
        self.assertIn("kubernetes", result.missing_required_skills)
        self.assertIn("golang", result.missing_required_skills)
        self.assertNotIn("python", result.missing_required_skills)

    def test_missing_job_requirements_not_treated_as_verified_matches(self):
        """Requirements not specified by the job are not treated as verified matches."""
        candidate = build_candidate_profile_from_text(self.python_backend_resume_text, filename="john.pdf")
        
        # Job with no preferred skills specified
        job = JobProfile(
            job_id="job-minimal-reqs",
            title="Software Developer",
            required_skills=["python"],
            preferred_skills=[],  # Not specified
        )
        
        result = match_candidate_to_job(candidate, job)
        
        # Preferred skills component score should be neutral baseline (50.0), not 100.0 free match
        self.assertAlmostEqual(result.component_scores["preferred_skills"], 50.0, places=1)
        # Required skills is 100.0 (Python matched)
        self.assertAlmostEqual(result.component_scores["required_skills"], 100.0, places=1)

    def test_matching_results_explain_the_evidence_behind_their_scores(self):
        """Matching results expose component scores and clear human-readable explanations."""
        candidate = build_candidate_profile_from_text(self.data_analyst_resume_text, filename="jane.pdf")
        
        job = JobProfile(
            job_id="job-data-analyst-1",
            title="Junior Data Analyst",
            seniority="Junior",
            required_skills=["sql", "tableau", "excel"],
            preferred_skills=["python", "power bi"],
            raw_location="Chicago, IL",
        )
        
        result = match_candidate_to_job(candidate, job)
        
        # Must have explainable breakdown on 0-100 scale
        self.assertIsNotNone(result.component_scores)
        self.assertGreater(result.component_scores["required_skills"], 90.0)
        self.assertGreater(result.component_scores["preferred_skills"], 90.0)
        self.assertGreater(result.component_scores["role_affinity"], 80.0)
        
        # Human-readable explanation traces to real metrics
        self.assertTrue(len(result.explanation) > 20)
        self.assertIn("match", result.explanation.lower())

    def test_user_entered_target_roles_do_not_override_contradictory_resume_evidence(self):
        """User-entered target roles do not override contradictory resume evidence."""
        # Candidate only has Data Analytics skills
        candidate = build_candidate_profile_from_text(self.data_analyst_resume_text, filename="jane.pdf")
        
        # User explicitly adds an unrelated target role in profile settings
        target_roles = ["Chief Medical Officer", "Aerospace Propulsion Engineer"]
        
        recommendations = recommend_roles_for_candidate(candidate, profile_target_roles=target_roles)
        
        # The engine must NOT recommend Chief Medical Officer with high confidence or invent medical qualifications
        top_rec = recommendations[0]
        self.assertNotEqual(top_rec["role_title"], "Chief Medical Officer")
        self.assertTrue("Analyst" in top_rec["role_title"] or "Data" in top_rec["role_title"])

    def test_fallback_keywords_not_fabricated_when_extraction_fails(self):
        """Never quietly replace a failed resume parse with generic fallback skills as extracted facts."""
        empty_profile = build_candidate_profile_from_text("", filename="failed_parse.pdf")
        
        self.assertEqual(empty_profile.chars_extracted, 0)
        self.assertEqual(empty_profile.extracted_skills, [])
        self.assertEqual(empty_profile.degrees, [])
        self.assertEqual(empty_profile.projects, [])
        
        # Recommendations for an unparsed resume should not fabricate HIGH confidence claims
        recs = recommend_roles_for_candidate(empty_profile)
        for r in recs:
            self.assertNotEqual(r["confidence"], "HIGH")
            self.assertEqual(r["supporting_skills"], [])


if __name__ == "__main__":
    unittest.main()
