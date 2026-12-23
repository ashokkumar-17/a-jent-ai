"""Regression coverage for fail-closed MongoDB persistence and reads."""
import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import db


class TestMongoFailClosedPaths(unittest.TestCase):
    def required_env(self):
        return patch.dict(os.environ, {
            "MONGODB_REQUIRED": "true",
            "FLASK_ENV": "development",
        }, clear=False)

    def test_save_raw_jobs_raises_when_required_mongodb_write_fails(self):
        mock_db = MagicMock()
        mock_db.jobs.bulk_write.side_effect = OSError("write unavailable")
        fake_pymongo = SimpleNamespace(UpdateOne=lambda *args, **kwargs: object())
        with self.required_env(), patch.object(db, "_connected", True), \
             patch.object(db, "_db", mock_db), patch.dict(sys.modules, {"pymongo": fake_pymongo}):
            with self.assertRaisesRegex(RuntimeError, "mongodb_operation_failed:save_raw_jobs"):
                db.save_raw_jobs([{"id": "job-1", "title": "Engineer"}])

    def test_user_id_lookup_does_not_hide_required_mongodb_failure(self):
        mock_db = MagicMock()
        mock_db.users.find_one.side_effect = OSError("read unavailable")
        with self.required_env(), patch.object(db, "_connected", True), patch.object(db, "_db", mock_db):
            with self.assertRaisesRegex(RuntimeError, "mongodb_operation_failed:user_id_exists"):
                db._user_id_exists("usr_candidate")

    def test_missing_mongodb_profile_does_not_read_stale_json(self):
        mock_db = MagicMock()
        mock_db.user_profiles.find_one.return_value = None
        with self.required_env(), patch.object(db, "_connected", True), patch.object(db, "_db", mock_db), \
             patch.object(db, "USER_PROFILES_FILE") as json_file:
            json_file.exists.return_value = True
            json_file.read_text.return_value = '{"usr_candidate": {"name": "stale"}}'
            self.assertEqual(db.get_user_profile("usr_candidate"), {"user_id": "usr_candidate"})
            json_file.exists.assert_not_called()

    def test_missing_mongodb_settings_do_not_read_stale_json(self):
        mock_db = MagicMock()
        mock_db.user_settings.find_one.return_value = None
        with self.required_env(), patch.object(db, "_connected", True), patch.object(db, "_db", mock_db), \
             patch.object(db, "USER_SETTINGS_FILE") as json_file:
            json_file.exists.return_value = True
            self.assertEqual(db.get_user_settings("usr_candidate"), {"user_id": "usr_candidate"})
            json_file.exists.assert_not_called()

    def test_missing_mongodb_order_does_not_read_stale_json(self):
        mock_db = MagicMock()
        mock_db.orders.find_one.return_value = None
        with self.required_env(), patch.object(db, "_connected", True), patch.object(db, "_db", mock_db), \
             patch.object(db, "ORDERS_FILE") as json_file:
            json_file.exists.return_value = True
            self.assertIsNone(db.get_order("ord_missing"))
            json_file.exists.assert_not_called()

    def test_empty_mongodb_cycle_stats_do_not_read_stale_json(self):
        mock_db = MagicMock()
        mock_db.cycle_stats.find.return_value.sort.return_value = []
        with self.required_env(), patch.object(db, "_connected", True), patch.object(db, "_db", mock_db), \
             patch.object(db, "CYCLE_STATS_FILE") as json_file:
            json_file.exists.return_value = True
            self.assertEqual(db.load_cycle_stats(), [])
            json_file.exists.assert_not_called()


if __name__ == "__main__":
    unittest.main()
