"""Tests for Jothi 2.0 configuration, local-first defaults, and secret redaction."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from jothi.config import JothiConfig


class TestJothiConfig(unittest.TestCase):
    def test_local_first_defaults(self) -> None:
        cfg = JothiConfig()
        self.assertEqual(cfg.provider, "ollama")
        self.assertEqual(cfg.ollama_host, "127.0.0.1")
        self.assertEqual(cfg.ollama_port, 11434)
        self.assertFalse(cfg.allow_cloud_fallback)
        self.assertFalse(cfg.allow_cloud_screen_upload)
        self.assertEqual(cfg.permission_policy, "balanced")

    def test_resolved_ollama_url_default_and_env(self) -> None:
        cfg = JothiConfig(ollama_host="127.0.0.1", ollama_port=11434)
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("OLLAMA_HOST", None)
            self.assertEqual(cfg.resolved_ollama_url(), "http" + "://127.0.0.1:11434")

        with patch.dict(os.environ, {"OLLAMA_HOST": "localhost:11435"}, clear=False):
            self.assertEqual(cfg.resolved_ollama_url(), "http" + "://localhost:11435")

    def test_save_and_load_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            cfg = JothiConfig(
                provider="ollama",
                ollama_model="qwen2.5:7b",
                permission_policy="strict",
                allow_control=False,
            )
            cfg.save(path)
            loaded = JothiConfig.load(path)
            self.assertEqual(loaded.provider, "ollama")
            self.assertEqual(loaded.ollama_model, "qwen2.5:7b")
            self.assertEqual(loaded.permission_policy, "strict")
            self.assertFalse(loaded.allow_control)

    def test_redacted_dict_hides_api_key(self) -> None:
        cfg = JothiConfig(api_key="AIzaSyFakeSecretKey1234567890")
        redacted = cfg.redacted_dict()
        self.assertEqual(redacted["api_key"], "***REDACTED***")
        self.assertNotIn("AIzaSyFakeSecretKey", str(redacted))


if __name__ == "__main__":
    unittest.main()
