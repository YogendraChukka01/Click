"""Tests for Jothi 2.0 Persistent Memory Layer (SQLite, CRUD, retrieval, secret blocking)."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from jothi.memory.manager import MemoryManager


class TestMemoryManager(unittest.TestCase):
    def test_preferences_and_facts_crud_and_persistence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "memory.db"
            mm = MemoryManager(db_path=db_path)
            try:
                mm.save_preference("preferred_editor", "VS Code")
                pref = mm.get_preference("preferred_editor")
                self.assertIsNotNone(pref)
                self.assertEqual(pref.value, "VS Code")

                fact = mm.save_fact("coding", "User prefers Python type hints and dataclasses.")
                self.assertGreater(fact.id, 0)

                updated = mm.update_fact(fact.id, "User prefers strict Python 3.12+ type hints.")
                self.assertTrue(updated)

                hits = mm.search_memory("type hints")
                self.assertTrue(any("3.12+" in h.content for h in hits))
            finally:
                mm.close()

            # Reopen database to confirm persistence across restarts
            mm2 = MemoryManager(db_path=db_path)
            try:
                pref2 = mm2.get_preference("preferred_editor")
                self.assertIsNotNone(pref2)
                self.assertEqual(pref2.value, "VS Code")
                facts = mm2.list_facts()
                self.assertEqual(len(facts), 1)
                self.assertIn("3.12+", facts[0].content)

                # Delete preference and fact
                self.assertTrue(mm2.delete_preference("preferred_editor"))
                self.assertIsNone(mm2.get_preference("preferred_editor"))
                self.assertTrue(mm2.delete_fact(fact.id))
                self.assertEqual(len(mm2.list_facts()), 0)
            finally:
                mm2.close()

    def test_memory_blocks_secrets_and_credentials(self) -> None:
        mm = MemoryManager(db_path=":memory:")
        try:
            with self.assertRaises(ValueError):
                mm.save_fact("keys", "My key is sk-1234567890abcdefghijklmnop")
            with self.assertRaises(ValueError):
                mm.save_preference("gemini_api_key", "AIzaSyD1234567890abcdefghijklmno")
        finally:
            mm.close()

    def test_working_memory_and_app_usage(self) -> None:
        mm = MemoryManager(db_path=":memory:")
        try:
            mm.set_working_value("active_file", "README.md")
            self.assertEqual(mm.get_working_value("active_file"), "README.md")
            mm.clear_working_memory()
            self.assertIsNone(mm.get_working_value("active_file"))

            mm.record_app_usage("Notepad")
            mm.record_app_usage("Notepad")
            mm.record_app_usage("Chrome")
            top = mm.frequent_apps(limit=2)
            self.assertEqual(top[0][0], "notepad")
            self.assertEqual(top[0][1], 2)
        finally:
            mm.close()


if __name__ == "__main__":
    unittest.main()
