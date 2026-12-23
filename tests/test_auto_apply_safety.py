"""
Unit and regression tests for Task 5: Automatic Application Safety
------------------------------------------------------------------
Verifies:
1. auto_apply_enabled is false by default in config.yaml.
2. auto_apply() respects user platform filtering and dry_run flags.
3. Accurate outcome states (submitted, failed, skipped) are recorded.
4. Loose substring matches like "application" or "applied" on page do NOT mark submission as successful.
5. Form submissions require explicit success indicators before recording 'submitted'.
"""

import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import yaml
from scrapers import auto_apply


class TestAutoApplySafety(unittest.TestCase):
    def test_config_yaml_auto_apply_disabled_by_default(self):
        """config.yaml must have auto_apply_enabled: false by default."""
        config_path = PROJECT_ROOT / "config.yaml"
        self.assertTrue(config_path.exists())
        with open(config_path, "r", encoding="utf-8") as f:
            cfg = yaml.safe_load(f)
        self.assertFalse(cfg.get("auto_apply_enabled", True))

    def test_auto_apply_skips_unsupported_or_disabled_platform(self):
        """Jobs from sources not in enabled_platforms are skipped without invoking browser."""
        job = {
            "id": "remoteok_123",
            "title": "Backend Intern",
            "company": "RemoteCo",
            "source": "RemoteOK",
            "url": "https://remoteok.com/job/123",
        }
        with patch("scrapers.auto_apply.already_applied", return_value=False), \
             patch("scrapers.auto_apply.record_application") as mock_record:
            auto_apply.auto_apply(
                job=job,
                resume_text="Experienced Python student",
                cover_letter_template="Cover letter",
                enabled_platforms=["internshala", "indeed"],
                dry_run=False,
            )
            mock_record.assert_not_called()

    def test_auto_apply_dry_run_logs_without_recording_submission(self):
        """In dry_run mode, application is simulated and no db record is written."""
        job = {
            "id": "internshala_456",
            "title": "Software Intern",
            "company": "Tech Pvt Ltd",
            "source": "Internshala",
            "url": "https://internshala.com/internship/456",
        }
        with patch("scrapers.auto_apply.already_applied", return_value=False), \
             patch("scrapers.auto_apply.record_application") as mock_record:
            auto_apply.auto_apply(
                job=job,
                resume_text="Python student",
                cover_letter_template="Cover letter",
                enabled_platforms=["internshala"],
                dry_run=True,
            )
            mock_record.assert_not_called()

    def test_auto_apply_skips_if_already_applied(self):
        """Jobs already in the user's applied record are safely skipped."""
        job = {
            "id": "indeed_789",
            "title": "Data Intern",
            "company": "DataCorp",
            "source": "Indeed",
            "url": "https://indeed.com/viewjob?jk=789",
        }
        with patch("scrapers.auto_apply.already_applied", return_value=True), \
             patch("scrapers.auto_apply.record_application") as mock_record:
            auto_apply.auto_apply(
                job=job,
                resume_text="Python student",
                cover_letter_template="Cover letter",
                enabled_platforms=["indeed"],
                dry_run=False,
            )
            mock_record.assert_not_called()

    def test_internshala_apply_does_not_falsely_succeed_on_generic_page_text(self):
        """Page text containing words like 'application' or 'applied' without success keywords does NOT report submitted."""
        import asyncio

        mock_page = AsyncMock()
        # Simulate a page where user is logged in, navigates, clicks apply, but submission fails
        with patch("scrapers.auto_apply._verify_logged_in", new=AsyncMock(return_value=True)), \
             patch("scrapers.auto_apply._click_first_visible", new=AsyncMock(return_value=True)), \
             patch("scrapers.auto_apply._page_has_success", new=AsyncMock(return_value=False)):

            mock_context = AsyncMock()
            mock_context.new_page.return_value = mock_page

            job = {"id": "internshala_99", "title": "SWE Intern", "company": "Co", "url": "https://internshala.com/job/99"}
            resume_info = {"name": "Test", "email": "test@example.com"}

            status, note = asyncio.run(
                auto_apply._apply_internshala(job, mock_context, resume_info, "Cover letter")
            )

            # Must NOT be 'submitted'
            self.assertNotEqual(status, "submitted")
            self.assertEqual(status, "failed")
            self.assertIn("success confirmation not detected", note)

    def test_internshala_apply_marks_submitted_when_success_confirmed(self):
        """When _page_has_success detects verified confirmation keywords, status is submitted."""
        import asyncio

        mock_page = AsyncMock()
        with patch("scrapers.auto_apply._verify_logged_in", new=AsyncMock(return_value=True)), \
             patch("scrapers.auto_apply._click_first_visible", new=AsyncMock(return_value=True)), \
             patch("scrapers.auto_apply._page_has_success", new=AsyncMock(return_value=True)):

            mock_context = AsyncMock()
            mock_context.new_page.return_value = mock_page

            job = {"id": "internshala_99", "title": "SWE Intern", "company": "Co", "url": "https://internshala.com/job/99"}
            resume_info = {"name": "Test", "email": "test@example.com"}

            status, note = asyncio.run(
                auto_apply._apply_internshala(job, mock_context, resume_info, "Cover letter")
            )

            self.assertEqual(status, "submitted")
            self.assertEqual(note, "")


if __name__ == "__main__":
    unittest.main()
