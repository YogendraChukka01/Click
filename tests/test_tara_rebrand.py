"""Verification tests for the Jothi -> Tara project rebranding and backward compatibility."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import jothi
from jothi.config import JothiConfig, TaraConfig, resolve_data_dir
from jothi.intelligence.manager import IntelligenceManager
from jothi.intelligence.providers.mock import MockProvider
from jothi.runtime.planner import TaskPlanner
from jothi.tools import create_default_registry
from jothi.tools.legacy import SYSTEM_PROMPT


class TestTaraRebrand(unittest.TestCase):
    def test_app_metadata_and_aliases(self) -> None:
        self.assertEqual(jothi.APP_NAME, "Tara")
        self.assertIs(TaraConfig, JothiConfig)

    def test_ai_brain_prompts_use_tara_identity(self) -> None:
        self.assertIn("Tara", SYSTEM_PROMPT)
        self.assertNotIn("Jothi", SYSTEM_PROMPT)
        self.assertIn("never pretend to have capabilities that are not implemented", SYSTEM_PROMPT.lower())

        cfg = TaraConfig(provider="mock")
        intel = IntelligenceManager(cfg, providers={"mock": MockProvider()})
        planner = TaskPlanner(intelligence=intel, registry=create_default_registry())
        prompt = planner._build_planner_prompt()
        self.assertIn("Tara's Task Planner", prompt)
        self.assertNotIn("Jothi", prompt)

    def test_non_destructive_data_dir_resolution(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp)
            # Fresh install defaults to ~/.tara
            self.assertEqual(resolve_data_dir(fake_home), fake_home / ".tara")

            # Existing ~/.jothi data is preserved when ~/.tara does not exist yet
            legacy = fake_home / ".jothi"
            legacy.mkdir()
            (legacy / "memory.db").write_bytes(b"sqlite-data")
            self.assertEqual(resolve_data_dir(fake_home), legacy)

            # Once ~/.tara exists, ~/.tara takes precedence
            tara_dir = fake_home / ".tara"
            tara_dir.mkdir()
            self.assertEqual(resolve_data_dir(fake_home), tara_dir)

    def test_user_facing_ui_and_entry_files_branded_as_tara(self) -> None:
        root = Path(__file__).resolve().parent.parent
        run_py = (root / "run.py").read_text(encoding="utf-8")
        hud_py = (root / "jothi" / "hud.py").read_text(encoding="utf-8")
        demo_py = (root / "jothi" / "demo.py").read_text(encoding="utf-8")

        self.assertIn('setApplicationName("Tara")', run_py)
        self.assertIn("Hi, I'm Tara", run_py)
        self.assertNotIn("[Jothi ERROR]", run_py)

        self.assertIn('"Tara Action Approval"', hud_py)
        self.assertIn('"Tara Settings"', hud_py)
        self.assertIn('"TARA  •  SETTINGS"', hud_py)
        self.assertIn('"Quit Tara"', hud_py)
        self.assertIn('"TARA"', hud_py)

        self.assertIn("Hi! I'm Tara", demo_py)
        self.assertTrue((root / "start_tara.bat").exists())
        self.assertTrue((root / "start_jothi.bat").exists())


if __name__ == "__main__":
    unittest.main()
