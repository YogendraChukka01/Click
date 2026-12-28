"""Verification tests confirming complete Tara branding and zero legacy references."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

import tara
from tara.config import CONFIG_DIR, TaraConfig
from tara.intelligence.manager import IntelligenceManager
from tara.intelligence.providers.mock import MockProvider
from tara.runtime.planner import TaskPlanner
from tara.tools import create_default_registry
from tara.tools.legacy import SYSTEM_PROMPT


class TestTaraIdentity(unittest.TestCase):
    def test_app_metadata_and_config_dir(self) -> None:
        self.assertEqual(tara.APP_NAME, "Tara")
        self.assertEqual(CONFIG_DIR.name, ".tara")

    def test_ai_brain_prompts_use_tara_identity(self) -> None:
        self.assertIn("Tara", SYSTEM_PROMPT)
        self.assertIn("never pretend to have capabilities that are not implemented", SYSTEM_PROMPT.lower())

        cfg = TaraConfig(provider="mock")
        intel = IntelligenceManager(cfg, providers={"mock": MockProvider()})
        planner = TaskPlanner(intelligence=intel, registry=create_default_registry())
        prompt = planner._build_planner_prompt()
        self.assertIn("Tara's Task Planner", prompt)

    def test_user_facing_ui_and_entry_files_branded_as_tara(self) -> None:
        root = Path(__file__).resolve().parent.parent
        run_py = (root / "run.py").read_text(encoding="utf-8")
        hud_py = (root / "tara" / "hud.py").read_text(encoding="utf-8")
        demo_py = (root / "tara" / "demo.py").read_text(encoding="utf-8")

        self.assertIn('setApplicationName("Tara")', run_py)
        self.assertIn("Hi, I'm Tara", run_py)
        self.assertIn('"Tara Action Approval"', hud_py)
        self.assertIn('"Tara Settings"', hud_py)
        self.assertIn('"TARA  •  SETTINGS"', hud_py)
        self.assertIn('"Quit Tara"', hud_py)
        self.assertIn('"TARA"', hud_py)
        self.assertIn("Hi! I'm Tara", demo_py)
        self.assertTrue((root / "start_tara.bat").exists())

    def test_zero_legacy_name_references_in_codebase(self) -> None:
        root = Path(__file__).resolve().parent.parent
        legacy_pat = re.compile("jo" + "thi", re.IGNORECASE)
        hits: list[str] = []
        for p in root.rglob("*"):
            if not p.is_file() or ".git" in p.parts or "__pycache__" in p.parts:
                continue
            if p.suffix not in {".py", ".md", ".txt", ".bat", ""}:
                continue
            text = p.read_text(encoding="utf-8", errors="ignore")
            if legacy_pat.search(text):
                hits.append(str(p.relative_to(root)))
        self.assertEqual(hits, [], f"Unexpected legacy references found in: {hits}")


if __name__ == "__main__":
    unittest.main()
