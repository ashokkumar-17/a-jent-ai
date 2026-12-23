"""Reliability tests for AI conversation persistence."""
import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from a_jent import storage


class TestConversationPersistencePolicy(unittest.TestCase):
    def test_optional_local_mode_swallows_database_outage(self):
        fake = SimpleNamespace(MongoClient=MagicMock(side_effect=OSError("offline")))
        with patch.dict(os.environ, {"MONGODB_URI": "mongodb://example/a"}, clear=False), \
             patch.dict(sys.modules, {"pymongo": fake}), \
             patch.dict(os.environ, {"MONGODB_REQUIRED": "false", "FLASK_ENV": "development"}):
            self.assertIsNone(storage.save_conversation("u1", "hello", "hi"))

    def test_required_mode_raises_on_database_write_failure(self):
        database = MagicMock()
        database.agent_conversations.insert_one.side_effect = OSError("write failed")
        client = MagicMock()
        client.get_database.return_value = database
        fake = SimpleNamespace(MongoClient=MagicMock(return_value=client))
        with patch.dict(os.environ, {
            "MONGODB_URI": "mongodb://example/a",
            "MONGODB_REQUIRED": "true",
            "FLASK_ENV": "development",
        }, clear=False), patch.dict(sys.modules, {"pymongo": fake}):
            with self.assertRaisesRegex(RuntimeError, "mongodb_operation_failed:save_conversation"):
                storage.save_conversation("u1", "hello", "hi")

    def test_production_mode_raises_when_uri_missing(self):
        with patch.dict(os.environ, {
            "MONGODB_URI": "",
            "MONGODB_REQUIRED": "false",
            "FLASK_ENV": "production",
        }, clear=False):
            with self.assertRaisesRegex(RuntimeError, "mongodb_required_but_uri_missing"):
                storage.save_conversation("u1", "hello", "hi")


if __name__ == "__main__":
    unittest.main()
